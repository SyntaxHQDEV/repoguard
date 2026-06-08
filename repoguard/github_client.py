"""GitHub API client with rate-limit awareness."""

import os
import time
import requests
from datetime import datetime, timezone, timedelta
from typing import Any

DEFAULT_TIMEOUT = 15


class GitHubClient:
    def __init__(self, token: str | None = None):
        self.token = token or os.environ.get("GITHUB_TOKEN", "")
        self._rate_limit_remaining = 5000
        self._rate_limit_reset = 0

    @property
    def headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "RepoGuard/0.1",
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _check_rate_limit(self):
        if self._rate_limit_remaining < 10 and time.time() < self._rate_limit_reset:
            wait = self._rate_limit_reset - time.time() + 2
            time.sleep(max(wait, 0))

    def _update_rate_limit(self, response: requests.Response):
        self._rate_limit_remaining = int(response.headers.get("X-RateLimit-Remaining", 5000))
        self._rate_limit_reset = int(response.headers.get("X-RateLimit-Reset", 0))

    def get(self, path: str, **params) -> dict[str, Any] | list[Any] | None:
        self._check_rate_limit()
        url = f"https://api.github.com{path}"
        try:
            r = requests.get(url, headers=self.headers, params=params, timeout=DEFAULT_TIMEOUT)
            self._update_rate_limit(r)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        except Exception:
            return None

    def get_repo(self, owner: str, repo: str) -> dict | None:
        data = self.get(f"/repos/{owner}/{repo}")
        return data if isinstance(data, dict) else None

    def get_repo_topics(self, owner: str, repo: str) -> dict | None:
        data = self.get(f"/repos/{owner}/{repo}/topics", **{
            "Accept": "application/vnd.github.mercy-preview+json"
        })
        return data if isinstance(data, dict) else None

    def get_issues(self, owner: str, repo: str, state: str = "open", per_page: int = 30) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/issues", state=state, per_page=per_page, sort="updated")
        if isinstance(data, list):
            return [i for i in data if "pull_request" not in i]
        return []

    def get_pull_requests(self, owner: str, repo: str, state: str = "open", per_page: int = 20) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/pulls", state=state, per_page=per_page, sort="updated")
        return data if isinstance(data, list) else []

    def get_contributors(self, owner: str, repo: str, per_page: int = 10) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/contributors", per_page=per_page)
        return data if isinstance(data, list) else []

    def get_community_profile(self, owner: str, repo: str) -> dict | None:
        data = self.get(f"/repos/{owner}/{repo}/community/profile")
        return data if isinstance(data, dict) else None

    def get_workflow_runs(self, owner: str, repo: str, per_page: int = 5) -> dict | None:
        data = self.get(f"/repos/{owner}/{repo}/actions/runs", per_page=per_page)
        return data if isinstance(data, dict) else None

    def get_dependency_graph(self, owner: str, repo: str) -> dict | None:
        data = self.get(f"/repos/{owner}/{repo}/dependency-graph/sbom")
        return data if isinstance(data, dict) else None

    def get_releases(self, owner: str, repo: str, per_page: int = 5) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/releases", per_page=per_page)
        return data if isinstance(data, list) else []

    def get_tags(self, owner: str, repo: str, per_page: int = 20) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/tags", per_page=per_page)
        return data if isinstance(data, list) else []
