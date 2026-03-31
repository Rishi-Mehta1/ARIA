"""GitHub MCP tool — searches repos, issues, PRs, and code via GitHub REST API."""

from __future__ import annotations

import time

import httpx
from pydantic import BaseModel

from core.config import get_settings
from core.logger import get_logger
from tools.base import BaseTool, ToolParameter, ToolResult

logger = get_logger(__name__)

_HTTP_TIMEOUT = 15.0


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class GitHubRepo(BaseModel):
    repo_id: int
    full_name: str
    description: str | None
    url: str
    stars: int
    forks: int
    open_issues: int
    language: str | None
    topics: list[str]
    updated_at: str
    is_private: bool


class GitHubIssue(BaseModel):
    issue_id: int
    number: int
    title: str
    state: str
    body: str | None
    author: str
    labels: list[str]
    assignees: list[str]
    created_at: str
    updated_at: str
    url: str
    is_pull_request: bool
    comments: int


class GitHubSearchResponse(BaseModel):
    query: str
    search_type: str
    results: list[GitHubRepo | GitHubIssue]
    total_count: int
    returned_count: int
    search_ms: int


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class GitHubTool(BaseTool):
    """GitHub search across repos, issues, PRs, and code via GitHub REST API."""

    @property
    def name(self) -> str:
        return "github_search"

    @property
    def description(self) -> str:
        return (
            "Searches GitHub for repositories, issues, pull requests, or code. "
            "Use when the user asks about GitHub repos, open issues, PRs, or code snippets. "
            "Requires a GitHub Personal Access Token for authenticated requests "
            "(higher rate limits and access to private repos if token has permission). "
            "Returns structured data with title, URL, state, author, and metadata. "
            "Do NOT use for non-GitHub questions — use web_search for general queries."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="query",
                type="string",
                description="Search query. Supports GitHub search syntax: repo:, user:, label:, state:, language:",
                required=True,
            ),
            ToolParameter(
                name="search_type",
                type="string",
                description="What to search: 'repos', 'issues', 'prs', 'code'",
                required=False,
                default="repos",
                enum=["repos", "issues", "prs", "code"],
            ),
            ToolParameter(
                name="max_results",
                type="integer",
                description="Max results to return (default 10, max 30)",
                required=False,
                default=10,
            ),
            ToolParameter(
                name="sort",
                type="string",
                description="Sort order: 'best_match', 'stars', 'updated', 'created'",
                required=False,
                default="best_match",
                enum=["best_match", "stars", "updated", "created"],
            ),
            ToolParameter(
                name="state",
                type="string",
                description="For issues/PRs only: 'open', 'closed', 'all'",
                required=False,
                default="open",
                enum=["open", "closed", "all"],
            ),
        ]

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _get_headers(self) -> dict:
        """Build request headers. Omits Authorization if no token is set."""
        settings = get_settings()
        token = settings.GITHUB_TOKEN
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        else:
            logger.warning(
                "GitHub requests are unauthenticated — limited to 60 req/hr. "
                "Set GITHUB_TOKEN in .env for higher limits."
            )
        return headers

    async def _search_repos(
        self, query: str, max_results: int, sort: str
    ) -> list[GitHubRepo]:
        settings = get_settings()
        params: dict = {"q": query, "per_page": max_results}
        if sort != "best_match":
            params["sort"] = sort

        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(
                f"{settings.GITHUB_API_BASE}/search/repositories",
                params=params,
                headers=self._get_headers(),
            )

        _raise_for_github_status(response, query)
        items = response.json().get("items", [])
        return [
            GitHubRepo(
                repo_id=item["id"],
                full_name=item["full_name"],
                description=item.get("description"),
                url=item["html_url"],
                stars=item["stargazers_count"],
                forks=item["forks_count"],
                open_issues=item["open_issues_count"],
                language=item.get("language"),
                topics=item.get("topics", []),
                updated_at=item["updated_at"],
                is_private=item["private"],
            )
            for item in items
        ]

    async def _search_issues(
        self,
        query: str,
        max_results: int,
        sort: str,
        state: str,
        is_pr: bool,
    ) -> list[GitHubIssue]:
        settings = get_settings()
        kind = "pr" if is_pr else "issue"
        full_query = f"{query} is:{kind} state:{state}"
        params: dict = {"q": full_query, "per_page": max_results}
        if sort != "best_match":
            params["sort"] = sort

        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(
                f"{settings.GITHUB_API_BASE}/search/issues",
                params=params,
                headers=self._get_headers(),
            )

        _raise_for_github_status(response, query)
        items = response.json().get("items", [])
        return [
            GitHubIssue(
                issue_id=item["id"],
                number=item["number"],
                title=item["title"],
                state=item["state"],
                body=(item.get("body") or "")[:500] or None,
                author=item["user"]["login"],
                labels=[lbl["name"] for lbl in item.get("labels", [])],
                assignees=[a["login"] for a in item.get("assignees", [])],
                created_at=item["created_at"],
                updated_at=item["updated_at"],
                url=item["html_url"],
                is_pull_request="pull_request" in item,
                comments=item.get("comments", 0),
            )
            for item in items
        ]

    async def _search_code(self, query: str, max_results: int) -> list[dict]:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(
                f"{settings.GITHUB_API_BASE}/search/code",
                params={"q": query, "per_page": max_results},
                headers=self._get_headers(),
            )

        _raise_for_github_status(response, query)
        items = response.json().get("items", [])
        return [
            {
                "name": item["name"],
                "path": item["path"],
                "repo": item["repository"]["full_name"],
                "url": item["html_url"],
                "sha": item["sha"],
            }
            for item in items
        ]

    # ------------------------------------------------------------------
    # execute()
    # ------------------------------------------------------------------

    async def execute(self, **kwargs) -> ToolResult:
        t0 = time.monotonic()
        settings = get_settings()
        token = settings.GITHUB_TOKEN

        query: str = kwargs["query"]
        search_type: str = kwargs.get("search_type", "repos")
        max_results: int = min(int(kwargs.get("max_results", 10)), 30)
        sort: str = kwargs.get("sort", "best_match")
        state: str = kwargs.get("state", "open")

        # Code search always requires a token
        if search_type == "code" and not token:
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error="Code search requires GITHUB_TOKEN. Set it in .env.",
                execution_ms=int((time.monotonic() - t0) * 1000),
            )

        try:
            ts = time.monotonic()
            if search_type == "repos":
                results = await self._search_repos(query, max_results, sort)
                total_count = len(results)
            elif search_type == "issues":
                results = await self._search_issues(query, max_results, sort, state, is_pr=False)
                total_count = len(results)
            elif search_type == "prs":
                results = await self._search_issues(query, max_results, sort, state, is_pr=True)
                total_count = len(results)
            else:  # code
                raw = await self._search_code(query, max_results)
                search_ms = int((time.monotonic() - ts) * 1000)
                return ToolResult(
                    tool_name=self.name,
                    success=True,
                    result={
                        "query": query,
                        "search_type": "code",
                        "results": raw,
                        "total_count": len(raw),
                        "returned_count": len(raw),
                        "search_ms": search_ms,
                    },
                    execution_ms=int((time.monotonic() - t0) * 1000),
                    metadata={"search_type": "code", "query": query, "authenticated": bool(token)},
                )

            search_ms = int((time.monotonic() - ts) * 1000)
            response = GitHubSearchResponse(
                query=query,
                search_type=search_type,
                results=results,
                total_count=total_count,
                returned_count=len(results),
                search_ms=search_ms,
            )

            return ToolResult(
                tool_name=self.name,
                success=True,
                result=response.model_dump(),
                execution_ms=int((time.monotonic() - t0) * 1000),
                metadata={
                    "search_type": search_type,
                    "query": query,
                    "authenticated": bool(token),
                },
            )

        except _GitHubRateLimitError:
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error="GitHub rate limit exceeded. Add GITHUB_TOKEN to .env for higher limits.",
                execution_ms=int((time.monotonic() - t0) * 1000),
            )
        except _GitHubInvalidQueryError:
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=f"Invalid GitHub search query: {query}",
                execution_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )


# ---------------------------------------------------------------------------
# Private exceptions + status helper
# ---------------------------------------------------------------------------


class _GitHubRateLimitError(Exception):
    pass


class _GitHubInvalidQueryError(Exception):
    pass


def _raise_for_github_status(response: httpx.Response, query: str) -> None:
    if response.status_code == 403:
        raise _GitHubRateLimitError()
    if response.status_code == 422:
        raise _GitHubInvalidQueryError(query)
    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"GitHub API returned HTTP {response.status_code}: {response.text[:200]}"
        )
