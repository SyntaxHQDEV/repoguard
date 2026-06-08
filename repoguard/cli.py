"""RepoGuard CLI — Audit the health of any public GitHub repository."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .github_client import GitHubClient
from .checks import RepoChecks
from .reporter import terminal_report, json_report, markdown_report


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="repoguard",
        description="Audit the health of any public GitHub repository.",
    )
    p.add_argument("repo", nargs="?", help="Repository as owner/repo (e.g. tweepy/tweepy)")
    p.add_argument("--version", action="version", version=f"repoguard {__version__}")
    p.add_argument("--json", action="store_true", help="Output as JSON")
    p.add_argument("--markdown", action="store_true", help="Output as Markdown")
    p.add_argument("--output", "-o", help="Write report to file")
    p.add_argument("--token", help="GitHub token (or set GITHUB_TOKEN env var)")
    p.add_argument("--fail-below", type=int, default=0,
                   help="Exit with code 1 if health score is below this threshold")
    return p.parse_args()


def resolve_repo(repo_arg: str | None) -> tuple[str, str] | None:
    if repo_arg and "/" in repo_arg:
        owner, repo = repo_arg.split("/", 1)
        return owner.strip(), repo.strip()
    remote = os.popen("git remote get-url origin 2>/dev/null").read().strip()
    if remote:
        for pattern in [
            r"github\.com[:/]([^/]+)/([^/\s.]+?)(?:\.git)?$",
            r"github\.com/([^/]+)/([^/\s.]+?)(?:\.git)?$",
        ]:
            import re
            m = re.search(pattern, remote)
            if m:
                return m.group(1), m.group(2)
    return None


def main():
    args = parse_args()

    resolved = resolve_repo(args.repo)
    if not resolved:
        print("Usage: repoguard owner/repo")
        print("       or run from within a git repository with a GitHub remote.")
        sys.exit(1)

    owner, repo_name = resolved

    token = args.token or os.environ.get("GITHUB_TOKEN", "")
    client = GitHubClient(token)
    checks = RepoChecks(client)

    report = checks.run_all(owner, repo_name)

    if args.json:
        output = json.dumps(json_report(report), indent=2)
    elif args.markdown:
        output = markdown_report(report)
    else:
        output = terminal_report(report)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"Report written to {args.output}")
    else:
        print(output)

    if args.fail_below > 0 and report.health_score < args.fail_below:
        sys.exit(1)


if __name__ == "__main__":
    main()
