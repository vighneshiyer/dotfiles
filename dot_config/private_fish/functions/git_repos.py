import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

console = Console(highlight=False)
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )


def discover(paths):
    repos = []
    for p in paths:
        path = Path(p).expanduser()
        if not path.exists():
            console.print(f"[yellow]Warning:[/] path '{p}' does not exist, skipping...")
        elif (path / ".git").exists():
            repos.append(path.resolve())
        elif path.is_dir():
            repos.extend(sub.resolve() for sub in sorted(path.iterdir()) if (sub / ".git").exists())
        else:
            console.print(f"[yellow]Warning:[/] '{p}' is not a directory, skipping...")
    if not repos:
        console.print("No git repositories found.")
    return repos


class RepoTask:
    def __init__(self, repo):
        self.repo = repo
        self.progress = ""
        self.ok = None
        self.detail = ""
        self.spinner = Spinner("dots", style="yellow")

    def work(self):
        raise NotImplementedError

    def run(self):
        try:
            self.ok, self.detail = self.work()
        except Exception as e:
            self.ok, self.detail = False, f"error: {e}"

    def row(self):
        if self.ok is None:
            return self.spinner, self.repo.name, Text(self.progress, style="dim")
        if self.ok:
            return Text("✓", style="green"), self.repo.name, Text(self.detail, style="dim")
        return Text("✗", style="red"), self.repo.name, Text(self.detail, style="red")


def run_live(title, tasks):
    def render():
        table = Table.grid(padding=(0, 1))
        table.add_column(width=1)
        table.add_column(no_wrap=True)
        table.add_column(no_wrap=True, overflow="ellipsis", ratio=1)
        for t in tasks:
            table.add_row(*t.row())
        return Group(Text(title, style="cyan"), table)

    with ThreadPoolExecutor(max_workers=min(16, len(tasks))) as pool:
        futures = [pool.submit(t.run) for t in tasks]
        with Live(render(), console=console, refresh_per_second=12.5, get_renderable=render):
            for future in futures:
                future.result()


def print_repo_header(repo):
    console.print(f"\n[bold]{repo.name}[/]  [dim]{repo}[/]")


def print_branch(name, ahead, behind):
    if ahead and behind:
        console.print(f"  [magenta]{name} (diverged: {ahead} ahead, {behind} behind)[/]")
    elif behind:
        console.print(f"  [red]{name} (behind by {behind} commits)[/]")
    elif ahead:
        console.print(f"  [yellow]{name} (ahead by {ahead} commits)[/]")


def print_summary(problem_count, problem_label, ok_message):
    if problem_count:
        noun = "repository" if problem_count == 1 else "repositories"
        console.print(f"\n[red]{problem_count} {noun} {problem_label}.[/]")
    else:
        console.print(f"\n[green]{ok_message}[/]")


def parse_track(track):
    ahead = re.search(r"ahead (\d+)", track)
    behind = re.search(r"behind (\d+)", track)
    return int(ahead.group(1)) if ahead else 0, int(behind.group(1)) if behind else 0


@dataclass
class Branch:
    ref: str
    name: str
    upstream: str
    ahead: int
    behind: int
    gone: bool


def branches(repo):
    fmt = "%(refname)%00%(refname:short)%00%(upstream)%00%(upstream:track,nobracket)"
    result = []
    for line in git(repo, "for-each-ref", f"--format={fmt}", "refs/heads/").stdout.splitlines():
        ref, name, upstream, track = line.split("\0")
        if upstream:
            ahead, behind = parse_track(track)
            result.append(Branch(ref, name, upstream, ahead, behind, gone=track == "gone"))
    return result
