#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=13"]
# ///
import argparse
import sys

from rich.text import Text

from git_repos import RepoTask, console, discover, git, parse_track, print_branch, print_repo_header, print_summary, run_live

MAX_FILES_SHOWN = 10
CONFLICT_CODES = {"DD", "AU", "UD", "UA", "DU", "AA", "UU"}


class Status(RepoTask):
    def work(self):
        result = git(self.repo, "status", "--porcelain=v1", "--branch")
        if result.returncode != 0:
            return False, (result.stderr.strip().splitlines() or ["git status failed"])[-1]
        header, *self.files = result.stdout.splitlines()
        self.branch = header.removeprefix("## ").split("...")[0].split(" ")[0]
        self.ahead, _ = parse_track(header)

        counts = {"conflicted": 0, "staged": 0, "modified": 0, "untracked": 0}
        for line in self.files:
            code = line[:2]
            if code == "??":
                counts["untracked"] += 1
            elif code in CONFLICT_CODES:
                counts["conflicted"] += 1
            else:
                counts["staged"] += code[0] != " "
                counts["modified"] += code[1] != " "
        parts = [f"{n} {label}" for label, n in counts.items() if n]
        if self.ahead:
            parts.append(f"{self.ahead} unpushed")
        self.dirty = bool(parts)
        return not self.dirty, ", ".join(parts) or "clean"


def file_style(code):
    if code == "??":
        return "dim"
    if code in CONFLICT_CODES:
        return "magenta"
    return "red" if code[1] != " " else "green"


def main():
    parser = argparse.ArgumentParser(description="Report git repositories with uncommitted or unpushed changes")
    parser.add_argument("paths", nargs="+", help="repos, or directories containing repos one level down")
    args = parser.parse_args()

    repos = discover(args.paths)
    if not repos:
        return 1

    tasks = [Status(r) for r in repos]
    run_live(f"Checking {len(repos)} repositories...", tasks)

    dirty = [t for t in tasks if not t.ok]
    for t in dirty:
        print_repo_header(t.repo)
        if not hasattr(t, "dirty"):
            console.print("  ", Text(t.detail, style="red"), sep="")
            continue
        print_branch(t.branch, t.ahead, 0)
        for line in t.files[:MAX_FILES_SHOWN]:
            console.print("  ", Text(line, style=file_style(line[:2])), sep="")
        if len(t.files) > MAX_FILES_SHOWN:
            console.print(f"  [dim]... and {len(t.files) - MAX_FILES_SHOWN} more[/]")

    print_summary(len(dirty), "with uncommitted or unpushed changes", "All repositories are clean.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
