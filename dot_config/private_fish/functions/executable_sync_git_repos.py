#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13"]
# ///
import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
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


@dataclass
class Fetch:
    repo: Path
    last_line: str = ""
    output: list = field(default_factory=list)
    returncode: int | None = None
    spinner: Spinner = field(default_factory=lambda: Spinner("dots", style="yellow"))

    def run(self):
        try:
            proc = subprocess.Popen(
                ["git", "-C", str(self.repo), "fetch", "--all", "--verbose", "--progress"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=GIT_ENV,
            )
            buf = b""
            while chunk := proc.stdout.read1(4096):
                buf += chunk
                # git redraws progress with \r, so treat it as a line break too
                *lines, buf = re.split(rb"[\r\n]", buf)
                for raw in lines:
                    if line := raw.decode(errors="replace").strip():
                        self.output.append(line)
                        self.last_line = line
            if line := buf.decode(errors="replace").strip():
                self.output.append(line)
            self.returncode = proc.wait()
        except Exception as e:
            self.output.append(f"error: {e}")
            self.returncode = -1

    def summary(self):
        counts = {"updated": 0, "forced": 0, "new branches": 0, "new tags": 0, "pruned": 0}
        for line in self.output:
            if "[new branch]" in line:
                counts["new branches"] += 1
            elif "[new tag]" in line:
                counts["new tags"] += 1
            elif "[deleted]" in line:
                counts["pruned"] += 1
            elif "(forced update)" in line:
                counts["forced"] += 1
            elif re.match(r"[0-9a-f]+\.\.[0-9a-f]+ ", line):
                counts["updated"] += 1
        return ", ".join(f"{n} {label}" for label, n in counts.items() if n) or "up to date"

    def error(self):
        errors = [l for l in self.output if l.startswith(("fatal:", "error:"))]
        return (errors or self.output or ["failed"])[-1]

    def row(self):
        if self.returncode is None:
            return self.spinner, self.repo.name, Text(self.last_line, style="dim")
        if self.returncode == 0:
            return Text("✓", style="green"), self.repo.name, Text(self.summary(), style="dim")
        return Text("✗", style="red"), self.repo.name, Text(self.error(), style="red")


def status_table(fetches):
    table = Table.grid(padding=(0, 1))
    table.add_column(width=1)
    table.add_column(no_wrap=True)
    table.add_column(no_wrap=True, overflow="ellipsis", ratio=1)
    for f in fetches:
        table.add_row(*f.row())
    return Group(Text(f"Fetching {len(fetches)} repositories...", style="cyan"), table)


def fetch_all(repos):
    fetches = [Fetch(r) for r in repos]
    with ThreadPoolExecutor(max_workers=min(16, len(fetches))) as pool:
        futures = [pool.submit(f.run) for f in fetches]
        with Live(
            status_table(fetches),
            console=console,
            refresh_per_second=12.5,
            transient=False,
            vertical_overflow="visible",
            get_renderable=lambda: status_table(fetches),
        ):
            for future in futures:
                future.result()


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
        if not upstream:
            continue
        ahead = re.search(r"ahead (\d+)", track)
        behind = re.search(r"behind (\d+)", track)
        result.append(
            Branch(
                ref=ref,
                name=name,
                upstream=upstream,
                ahead=int(ahead.group(1)) if ahead else 0,
                behind=int(behind.group(1)) if behind else 0,
                gone=track == "gone",
            )
        )
    return result


def worktree_branches(repo):
    mapping, path = {}, None
    for line in git(repo, "worktree", "list", "--porcelain").stdout.splitlines():
        if line.startswith("worktree "):
            path = line.removeprefix("worktree ")
        elif line.startswith("branch "):
            mapping[line.removeprefix("branch ")] = path
    return mapping


def fast_forward(repo, branch, worktrees):
    # Avoid checking branches out: fetching into a ref only allows fast-forwards,
    # and a branch checked out in some worktree has to be merged there instead.
    if branch.ref in worktrees:
        return git(worktrees[branch.ref], "merge", "--ff-only", "--quiet", branch.upstream)
    return git(repo, "fetch", "--quiet", ".", f"{branch.upstream}:{branch.ref}")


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
    return repos


def main():
    parser = argparse.ArgumentParser(description="Fetch git repositories and report out-of-date branches")
    parser.add_argument("paths", nargs="+", help="repos, or directories containing repos one level down")
    parser.add_argument("-p", "--pull", action="store_true", help="fast-forward branches that are only behind")
    args = parser.parse_args()

    repos = discover(args.paths)
    if not repos:
        console.print("No git repositories found.")
        return 1

    fetch_all(repos)

    any_out_of_date = False
    to_pull = []
    for repo in repos:
        tracked = branches(repo)
        stale = [b for b in tracked if not b.gone and (b.ahead or b.behind)]
        gone = [b for b in tracked if b.gone]
        if args.pull:
            to_pull += [(repo, b) for b in stale if b.behind and not b.ahead]
        if not stale and not gone:
            continue

        console.print(f"\n[bold]{repo.name}[/]  [dim]{repo}[/]")
        for b in stale:
            any_out_of_date = True
            if b.ahead and b.behind:
                console.print(f"  [magenta]{b.name} (diverged: {b.ahead} ahead, {b.behind} behind)[/]")
            elif b.behind:
                console.print(f"  [red]{b.name} (behind by {b.behind} commits)[/]")
            else:
                console.print(f"  [yellow]{b.name} (ahead by {b.ahead} commits)[/]")
        if gone:
            console.print(f"  [dim]{len(gone)} branches whose upstream was deleted (git branch -vv | grep gone)[/]")

    if to_pull:
        console.print("\n[cyan]Fast-forwarding branches that are behind...[/]")
        worktrees = {}
        for repo, branch in to_pull:
            if repo not in worktrees:
                worktrees[repo] = worktree_branches(repo)
            result = fast_forward(repo, branch, worktrees[repo])
            if result.returncode == 0:
                console.print(f"  {repo.name}/{branch.name} [green]✓[/]")
            else:
                reason = (result.stderr.strip().splitlines() or ["failed"])[-1]
                console.print(f"  {repo.name}/{branch.name} [red]✗[/]", Text(reason, style="red"))

    if not any_out_of_date:
        console.print("\n[green]All repositories are synced.[/]")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
