"""Health checks for repository auditing."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Any, Callable

from .github_client import GitHubClient


@dataclass
class CheckResult:
    name: str
    passed: bool
    score: int
    max_score: int
    details: str = ""
    suggestion: str = ""

    def color(self) -> str:
        if self.passed:
            return "green"
        if self.score > 0:
            return "yellow"
        return "red"


@dataclass
class AuditReport:
    repo: str
    health_score: int
    max_score: int
    checks: list[CheckResult] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def percentage(self) -> float:
        return (self.health_score / self.max_score * 100) if self.max_score > 0 else 0

    def verdict(self) -> str:
        pct = self.percentage()
        if pct >= 90:
            return "Excellent"
        if pct >= 70:
            return "Good — needs attention in some areas"
        if pct >= 50:
            return "Fair — several improvements needed"
        return "Poor — significant work required"


class RepoChecks:
    def __init__(self, client: GitHubClient):
        self.client = client

    def _run(self, name: str, max_score: int, fn) -> CheckResult:
        try:
            passed, score, details, suggestion = fn()
            return CheckResult(
                name=name,
                passed=passed,
                score=score,
                max_score=max_score,
                details=details,
                suggestion=suggestion,
            )
        except Exception as e:
            return CheckResult(
                name=name,
                passed=False,
                score=0,
                max_score=max_score,
                details=f"Error running check: {e}",
                suggestion="Verify the repository exists and is public.",
            )

    def check_license(self, repo: dict) -> tuple[bool, int, str, str]:
        license_info = repo.get("license")
        if license_info and license_info.get("spdx_id") != "NOASSERTION":
            return True, 10, f"License: {license_info['spdx_id']}", ""
        return False, 0, "No license detected", "Add a LICENSE file to the repository root."

    def check_readme(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        readme = self.client.get(f"/repos/{owner}/{repo_name}/readme")
        if readme:
            size = readme.get("size", 0)
            return True, 10, f"README found ({size} bytes)", ""
        return False, 0, "No README found", "Add a README.md explaining what the project does."

    def check_description(self, repo: dict) -> tuple[bool, int, str, str]:
        desc = repo.get("description", "")
        if desc and len(desc) > 10:
            return True, 5, f"Description: {desc[:80]}", ""
        return False, 0, "No repository description", "Add a description in repo settings."

    def check_topics(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        topics = self.client.get_repo_topics(owner, repo_name)
        if topics:
            names = topics.get("names", [])
            if len(names) >= 3:
                return True, 5, f"Topics: {', '.join(names[:5])}", ""
            elif len(names) > 0:
                return False, 2, f"Only {len(names)} topic(s)", "Add at least 3 topics for discoverability."
        return False, 0, "No topics configured", "Add relevant topics in repo settings."

    def check_recent_activity(self, repo: dict) -> tuple[bool, int, str, str]:
        pushed = repo.get("pushed_at", "")
        updated = repo.get("updated_at", "")
        if pushed:
            pushed_dt = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
            days = (datetime.now(timezone.utc) - pushed_dt).days
            if days <= 30:
                return True, 10, f"Last push: {days} day(s) ago", ""
            elif days <= 90:
                return False, 5, f"Last push: {days} day(s) ago", "Consider pushing updates more frequently."
            return False, 2, f"Last push: {days} day(s) ago", "Repository appears inactive. Push recent changes."
        return False, 0, "No activity data", ""

    def check_stale_issues(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        issues = self.client.get_issues(owner, repo_name, state="open", per_page=100)
        cutoff = datetime.now(timezone.utc) - timedelta(days=90)
        stale = [i for i in issues if i.get("created_at") and
                 datetime.fromisoformat(i["created_at"].replace("Z", "+00:00")) < cutoff]
        total = len(issues)
        stale_count = len(stale)
        if total == 0:
            return True, 10, "No open issues", ""
        pct = stale_count / total * 100 if total > 0 else 0
        if pct <= 20:
            return True, 10, f"{stale_count}/{total} issues older than 90 days", ""
        elif pct <= 50:
            return False, 5, f"{stale_count}/{total} issues older than 90 days", "Consider closing or triaging stale issues."
        return False, 2, f"{stale_count}/{total} issues older than 90 days", "Many stale issues. Close outdated ones or add 'help wanted' labels."

    def check_open_prs(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        prs = self.client.get_pull_requests(owner, repo_name, state="open", per_page=100)
        cutoff = datetime.now(timezone.utc) - timedelta(days=60)
        stale = [p for p in prs if p.get("created_at") and
                 datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")) < cutoff]
        count = len(prs)
        stale_count = len(stale)
        if count == 0:
            return True, 5, "No open pull requests", ""
        if stale_count <= 3:
            return True, 5, f"{count} open PR(s), {stale_count} older than 60 days", ""
        return False, 3, f"{stale_count} stale PRs older than 60 days", "Review and merge or close stale pull requests."

    def check_contributors(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        contributors = self.client.get_contributors(owner, repo_name, per_page=50)
        count = len(contributors)
        if count >= 5:
            return True, 10, f"{count} contributors", ""
        elif count >= 2:
            return False, 5, f"Only {count} contributor(s)",
            "Encourage community contributions with good-first-issue labels."
        return False, 2, f"Only {count} contributor(s)",
        "Add contributing guide and good-first-issue labels to attract contributors."

    def check_community_files(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        profile = self.client.get_community_profile(owner, repo_name)
        if not profile:
            return False, 0, "Could not fetch community profile", ""
        pct = profile.get("health_percentage", 0)
        missing = []
        files = {
            "code_of_conduct": "CODE_OF_CONDUCT.md",
            "contributing": "CONTRIBUTING.md",
            "issue_template": "Issue template",
            "pull_request_template": "PR template",
        }
        for key, name in files.items():
            if not profile.get(key):
                missing.append(name)
        if pct >= 80:
            return True, 10, f"Community health: {pct}%", ""
        elif pct >= 50:
            return False, 5, f"Missing: {', '.join(missing[:3])}", "Add missing community files."
        return False, 2, f"Missing: {', '.join(missing[:3])}", "Add CODE_OF_CONDUCT.md, CONTRIBUTING.md, and issue/PR templates."

    def check_ci_status(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        runs = self.client.get_workflow_runs(owner, repo_name, per_page=5)
        if not runs or not runs.get("workflow_runs"):
            return False, 0, "No CI workflows detected",
            "Add GitHub Actions workflows for automated testing and linting."
        wf_runs = runs["workflow_runs"]
        failures = [r for r in wf_runs if r.get("conclusion") == "failure"]
        if not failures:
            return True, 10, f"{len(wf_runs)} workflow(s) passing", ""
        return False, 5, f"{len(failures)} failing workflow(s)",
        "Fix failing CI checks."

    def check_releases(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        releases = self.client.get_releases(owner, repo_name, per_page=5)
        tags = self.client.get_tags(owner, repo_name, per_page=5)
        has_releases = len(releases) > 0
        has_tags = len(tags) > 0
        if has_releases:
            latest = releases[0].get("tag_name", "unknown")
            return True, 5, f"Latest release: {latest}", ""
        elif has_tags:
            return False, 2, f"Tags exist but no GitHub Releases",
            "Create releases for important versions."
        return False, 0, "No releases or tags", "Tag and release your first version."

    def check_stars(self, repo: dict) -> tuple[bool, int, str, str]:
        stars = repo.get("stargazers_count", 0)
        if stars >= 50:
            return True, 5, f"{stars} stars", ""
        elif stars >= 10:
            return False, 3, f"{stars} stars (growing)", "Share the project to gain visibility."
        return False, 1, f"{stars} star(s)", "Share the project on social media and developer communities."

    def check_forks(self, repo: dict) -> tuple[bool, int, str, str]:
        forks = repo.get("forks_count", 0)
        if forks >= 5:
            return True, 5, f"{forks} forks", ""
        elif forks >= 1:
            return False, 3, f"Only {forks} fork(s)", ""
        return False, 1, "No forks yet", "Make the project easy to fork and contribute to."

    def check_branch_protection(self, owner: str, repo_name: str) -> tuple[bool, int, str, str]:
        data = self.client.get(f"/repos/{owner}/{repo_name}/branches")
        if not isinstance(data, list) or not data:
            return False, 0, "Could not fetch branches", ""
        default_branch = None
        for b in data:
            if b.get("name") in ("main", "master"):
                default_branch = b
                break
        if not default_branch:
            return False, 3, "Could not identify default branch", ""
        if default_branch.get("protected"):
            return True, 10, "Default branch is protected", ""
        return False, 5, "Default branch is not protected",
        "Enable branch protection rules for the default branch."

    def run_all(self, owner: str, repo_name: str) -> AuditReport:
        repo = self.client.get_repo(owner, repo_name)
        if not repo:
            report = AuditReport(
                repo=f"{owner}/{repo_name}",
                health_score=0,
                max_score=100,
                checks=[CheckResult(
                    name="Repository Access",
                    passed=False,
                    score=0,
                    max_score=0,
                    details=f"Could not access {owner}/{repo_name}.",
                    suggestion="Verify the repository exists and is public.",
                )],
            )
            return report

        checks: list[CheckResult] = []

        checks.append(self._run("License", 10, lambda: self.check_license(repo)))
        checks.append(self._run("README", 10, lambda: self.check_readme(owner, repo_name)))
        checks.append(self._run("Description", 5, lambda: self.check_description(repo)))
        checks.append(self._run("Topics", 5, lambda: self.check_topics(owner, repo_name)))
        checks.append(self._run("Recent Activity", 10, lambda: self.check_recent_activity(repo)))
        checks.append(self._run("Stale Issues", 10, lambda: self.check_stale_issues(owner, repo_name)))
        checks.append(self._run("Open PRs", 5, lambda: self.check_open_prs(owner, repo_name)))
        checks.append(self._run("Contributors", 10, lambda: self.check_contributors(owner, repo_name)))
        checks.append(self._run("Community Files", 10, lambda: self.check_community_files(owner, repo_name)))
        checks.append(self._run("CI/CD Status", 10, lambda: self.check_ci_status(owner, repo_name)))
        checks.append(self._run("Releases", 5, lambda: self.check_releases(owner, repo_name)))
        checks.append(self._run("Stars", 5, lambda: self.check_stars(repo)))
        checks.append(self._run("Forks", 5, lambda: self.check_forks(repo)))
        checks.append(self._run("Branch Protection", 10, lambda: self.check_branch_protection(owner, repo_name)))

        total = sum(c.score for c in checks)
        max_total = sum(c.max_score for c in checks)

        return AuditReport(
            repo=f"{owner}/{repo_name}",
            health_score=total,
            max_score=max_total,
            checks=checks,
            extra={
                "stars": repo.get("stargazers_count", 0),
                "forks": repo.get("forks_count", 0),
                "open_issues": repo.get("open_issues_count", 0),
                "language": repo.get("language", "Unknown"),
                "archived": repo.get("archived", False),
                "created_at": repo.get("created_at", ""),
                "updated_at": repo.get("updated_at", ""),
            },
        )
