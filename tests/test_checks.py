"""Tests for RepoGuard checks."""

import pytest
from repoguard.checks import RepoChecks, AuditReport, CheckResult, GitHubClient


class FakeClient(GitHubClient):
    def __init__(self, repo_data=None, topics=None, issues=None, prs=None,
                 contributors=None, community=None, workflows=None, releases=None,
                 tags=None, readme=None, branches=None):
        super().__init__(token="fake")
        self._repo = repo_data or {}
        self._topics = topics or {"names": []}
        self._issues = issues or []
        self._prs = prs or []
        self._contributors = contributors or []
        self._community = community or {"health_percentage": 0}
        self._workflows = workflows or {"workflow_runs": []}
        self._releases = releases or []
        self._tags = tags or []
        self._readme = readme
        self._branches = branches or []

    def get_repo(self, owner, repo):
        return self._repo

    def get_repo_topics(self, owner, repo):
        return self._topics

    def get_issues(self, owner, repo, **kwargs):
        return self._issues

    def get_pull_requests(self, owner, repo, **kwargs):
        return self._prs

    def get_contributors(self, owner, repo, **kwargs):
        return self._contributors

    def get_community_profile(self, owner, repo):
        return self._community

    def get_workflow_runs(self, owner, repo, **kwargs):
        return self._workflows

    def get_releases(self, owner, repo, **kwargs):
        return self._releases

    def get_tags(self, owner, repo, **kwargs):
        return self._tags

    def get(self, path, **params):
        if "/readme" in path:
            return self._readme
        if "/branches" in path:
            return self._branches
        return None


class TestRepoChecks:
    def setup_method(self):
        self.base_repo = {
            "license": {"spdx_id": "MIT"},
            "description": "A test repository for unit tests",
            "stargazers_count": 25,
            "forks_count": 8,
            "open_issues_count": 5,
            "language": "Python",
            "archived": False,
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2026-06-01T00:00:00Z",
            "pushed_at": "2026-06-05T00:00:00Z",
        }

    def make_client(self, **kwargs):
        return FakeClient(**{**{"repo_data": self.base_repo}, **kwargs})

    def test_license_pass(self):
        client = self.make_client()
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        assert result.health_score > 0
        c = next(c for c in result.checks if c.name == "License")
        assert c.passed

    def test_license_missing(self):
        repo = {**self.base_repo, "license": None}
        client = self.make_client(repo_data=repo)
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "License")
        assert not c.passed
        assert c.score == 0

    def test_readme_found(self):
        client = self.make_client(readme={"size": 5000})
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "README")
        assert c.passed

    def test_readme_missing(self):
        client = self.make_client(readme=None)
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "README")
        assert not c.passed

    def test_description_pass(self):
        client = self.make_client()
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Description")
        assert c.passed

    def test_description_missing(self):
        repo = {**self.base_repo, "description": None}
        client = self.make_client(repo_data=repo)
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Description")
        assert not c.passed

    def test_stale_issues(self):
        from datetime import datetime, timezone, timedelta
        old = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
        recent = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        client = self.make_client(issues=[
            {"created_at": old, "title": "Old bug"},
            {"created_at": old, "title": "Old feature"},
            {"created_at": recent, "title": "New issue"},
        ])
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Stale Issues")
        assert not c.passed

    def test_no_issues(self):
        client = self.make_client(issues=[])
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Stale Issues")
        assert c.passed

    def test_contributors(self):
        client = self.make_client(contributors=[{"login": "a"}, {"login": "b"}, {"login": "c"}, {"login": "d"}, {"login": "e"}])
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Contributors")
        assert c.passed

    def test_few_contributors(self):
        client = self.make_client(contributors=[{"login": "a"}])
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Contributors")
        assert not c.passed

    def test_ci_passing(self):
        client = self.make_client(workflows={"workflow_runs": [{"conclusion": "success"}]})
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "CI/CD Status")
        assert c.passed

    def test_ci_missing(self):
        client = self.make_client(workflows={"workflow_runs": []})
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "CI/CD Status")
        assert not c.passed

    def test_community_full(self):
        client = self.make_client(community={
            "health_percentage": 100,
            "code_of_conduct": {"url": "..."},
            "contributing": {"url": "..."},
            "issue_template": {"url": "..."},
            "pull_request_template": {"url": "..."},
        })
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Community Files")
        assert c.passed

    def test_community_empty(self):
        client = self.make_client(community={"health_percentage": 0})
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        c = next(c for c in result.checks if c.name == "Community Files")
        assert not c.passed

    def test_repo_not_found(self):
        client = FakeClient(repo_data=None)
        checks = RepoChecks(client)
        result = checks.run_all("nonexistent", "repo")
        assert result.health_score == 0

    def test_verdict_calculation(self):
        client = self.make_client()
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        assert result.percentage() > 0
        assert isinstance(result.verdict(), str)

    def test_report_json(self):
        from repoguard.reporter import json_report
        client = self.make_client()
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        data = json_report(result)
        assert data["repo"] == "test/repo"
        assert "health_score" in data
        assert len(data["checks"]) > 0

    def test_report_markdown(self):
        from repoguard.reporter import markdown_report
        client = self.make_client()
        checks = RepoChecks(client)
        result = checks.run_all("test", "repo")
        md = markdown_report(result)
        assert "test/repo" in md
        assert "Score" in md


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
