#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13"]
# ///
import argparse
import re
import subprocess
import sys

from rich.text import Text

from git_repos import (
    GIT_ENV,
    RepoTask,
    branches,
    console,
    discover,
    git,
    print_branch,
    print_repo_header,
    print_summary,
    run_live,
)


class Fetch(RepoTask):
    def work(self):
        proc = subprocess.Popen(
            ["git", "-C", str(self.repo), "fetch", "--all", "--verbose", "--progress"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=GIT_ENV,
        )
        output, buf = [], b""
        while chunk := proc.stdout.read1(4096):
            buf += chunk
            # git redraws progress with \r, so treat it as a line break too
            *lines, buf = re.split(rb"[\r\n]", buf)
            for raw in lines:
                if line := raw.decode(errors="replace").strip():
                    output.append(line)
                    self.progress = line
        if line := buf.decode(errors="replace").strip():
            output.append(line)
        if proc.wait() != 0:
            errors = [l for l in output if l.startswith(("fatal:", "error:"))]
            return False, (errors or output or ["fetch failed"])[-1]
        return True, summarize(output)


def summarize(output):
    counts = {"updated": 0, "forced": 0, "new branches": 0, "new tags": 0, "pruned": 0}
    for line in output:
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


def main():
    parser = argparse.ArgumentParser(description="Fetch git repositories and report out-of-date branches")
    parser.add_argument("paths", nargs="+", help="repos, or directories containing repos one level down")
    parser.add_argument("-p", "--pull", action="store_true", help="fast-forward branches that are only behind")
    args = parser.parse_args()

    repos = discover(args.paths)
    if not repos:
        return 1

    run_live(f"Fetching {len(repos)} repositories...", [Fetch(r) for r in repos])

    out_of_date = 0
    to_pull = []
    for repo in repos:
        tracked = branches(repo)
        stale = [b for b in tracked if not b.gone and (b.ahead or b.behind)]
        gone = [b for b in tracked if b.gone]
        if args.pull:
            to_pull += [(repo, b) for b in stale if b.behind and not b.ahead]
        if not stale and not gone:
            continue

        print_repo_header(repo)
        for b in stale:
            print_branch(b.name, b.ahead, b.behind)
        if gone:
            console.print(f"  [dim]{len(gone)} branches whose upstream was deleted (git branch -vv | grep gone)[/]")
        out_of_date += bool(stale)

    if to_pull:
        console.print("\n[cyan]Fast-forwarding branches that are behind...[/]")
        worktrees = {}
        for repo, branch in to_pull:
            if repo not in worktrees:
                worktrees[repo] = worktree_branches(repo)
            result = fast_forward(repo, branch, worktrees[repo])
            if result.returncode == 0:
                console.print(f"  [green]✓[/] {repo.name}/{branch.name}")
            else:
                reason = (result.stderr.strip().splitlines() or ["failed"])[-1]
                console.print(f"  [red]✗[/] {repo.name}/{branch.name}", Text(reason, style="red"))

    print_summary(out_of_date, "with out-of-date branches", "All repositories are synced.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
