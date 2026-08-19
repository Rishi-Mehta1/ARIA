"""Unit tests for GitHubTool — all HTTP calls are mocked."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tools.github_tool import GitHubTool
from tools.registry import get_registry


# ---------------------------------------------------------------------------
# Shared mock payloads
# ---------------------------------------------------------------------------

MOCK_REPO_RESPONSE = {
    "total_count": 1,
    "items": [
        {
            "id": 1,
            "full_name": "owner/repo",
            "description": "A test repo",
            "html_url": "https://github.com/owner/repo",
            "stargazers_count": 100,
            "forks_count": 20,
            "open_issues_count": 5,
            "language": "Python",
            "topics": ["ai", "ml"],
            "updated_at": "2025-01-01T00:00:00Z",
            "private": False,
        }
    ],
}

MOCK_ISSUE_RESPONSE = {
    "total_count": 1,
    "items": [
        {
            "id": 999,
            "number": 42,
            "title": "Fix the bug",
            "state": "open",
            "body": "Description here",
            "user": {"login": "contributor"},
            "labels": [{"name": "bug"}],
            "assignees": [],
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2025-01-02T00:00:00Z",
            "html_url": "https://github.com/owner/repo/issues/42",
            "comments": 3,
        }
    ],
}

MOCK_CODE_RESPONSE = {
    "total_count": 1,
    "items": [
        {
            "name": "main.py",
            "path": "src/main.py",
            "repository": {"full_name": "owner/repo"},
            "html_url": "https://github.com/owner/repo/blob/main/src/main.py",
            "sha": "abc123",
        }
    ],
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mock_response(json_data: dict, status_code: int = 200) -> MagicMock:
    mock = MagicMock()
    mock.status_code = status_code
    mock.json.return_value = json_data
    mock.text = str(json_data)
    return mock


def _patch_get(json_data: dict, status_code: int = 200):
    """Context manager that patches httpx.AsyncClient.get."""
    mock_resp = _mock_response(json_data, status_code)
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.get = AsyncMock(return_value=mock_resp)
    return patch("tools.github_tool.httpx.AsyncClient", return_value=mock_client)


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------


def test_github_schema():
    tool = GitHubTool()
    schema = tool.get_schema()
    assert schema.name == "github_search"
    assert len(schema.parameters) == 5


def test_search_type_enum():
    tool = GitHubTool()
    param = next(p for p in tool.parameters if p.name == "search_type")
    assert set(param.enum) == {"repos", "issues", "prs", "code"}


# ---------------------------------------------------------------------------
# Repo search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repo_search_success(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test_token")
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="test_token"))

    with _patch_get(MOCK_REPO_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="fastapi", search_type="repos")

    assert result.success is True
    assert result.result["returned_count"] == 1


@pytest.mark.asyncio
async def test_repo_full_name_mapped(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get(MOCK_REPO_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="test", search_type="repos")

    assert result.result["results"][0]["full_name"] == "owner/repo"


@pytest.mark.asyncio
async def test_repo_stars_mapped(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get(MOCK_REPO_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="test", search_type="repos")

    assert result.result["results"][0]["stars"] == 100


# ---------------------------------------------------------------------------
# Issue search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_issue_search_success(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get(MOCK_ISSUE_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="bug", search_type="issues")

    assert result.success is True
    assert result.result["returned_count"] == 1


@pytest.mark.asyncio
async def test_issue_number_mapped(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get(MOCK_ISSUE_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="bug", search_type="issues")

    assert result.result["results"][0]["number"] == 42


@pytest.mark.asyncio
async def test_issue_labels_mapped(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get(MOCK_ISSUE_RESPONSE):
        tool = GitHubTool()
        result = await tool.execute(query="bug", search_type="issues")

    assert result.result["results"][0]["labels"] == ["bug"]


# ---------------------------------------------------------------------------
# PR search — query must include is:pr
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pr_search_appends_is_pr_to_query(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    captured_params: list[dict] = []

    mock_resp = _mock_response(MOCK_ISSUE_RESPONSE)
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    async def fake_get(url, params=None, headers=None):
        captured_params.append(params or {})
        return mock_resp

    mock_client.get = fake_get

    with patch("tools.github_tool.httpx.AsyncClient", return_value=mock_client):
        tool = GitHubTool()
        await tool.execute(query="fix", search_type="prs")

    assert any("is:pr" in str(p.get("q", "")) for p in captured_params)


# ---------------------------------------------------------------------------
# Code search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_code_search_requires_token(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token=None))

    tool = GitHubTool()
    result = await tool.execute(query="def main", search_type="code")

    assert result.success is False
    assert "GITHUB_TOKEN" in result.error


# ---------------------------------------------------------------------------
# Clamping
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_max_results_clamped(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    captured: dict = {}

    mock_resp = _mock_response(MOCK_REPO_RESPONSE)
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    async def fake_get(url, params=None, headers=None):
        captured["per_page"] = (params or {}).get("per_page")
        return mock_resp

    mock_client.get = fake_get

    with patch("tools.github_tool.httpx.AsyncClient", return_value=mock_client):
        tool = GitHubTool()
        await tool.execute(query="test", max_results=100)

    assert captured["per_page"] == 30


# ---------------------------------------------------------------------------
# Unauthenticated path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unauthenticated_still_works_for_repos(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token=None))

    captured_headers: list[dict] = []

    mock_resp = _mock_response(MOCK_REPO_RESPONSE)
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    async def fake_get(url, params=None, headers=None):
        captured_headers.append(headers or {})
        return mock_resp

    mock_client.get = fake_get

    with patch("tools.github_tool.httpx.AsyncClient", return_value=mock_client):
        tool = GitHubTool()
        result = await tool.execute(query="fastapi", search_type="repos")

    assert result.success is True
    assert "Authorization" not in captured_headers[0]


# ---------------------------------------------------------------------------
# HTTP error handling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_403_returns_helpful_error(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get({}, status_code=403):
        tool = GitHubTool()
        result = await tool.execute(query="test", search_type="repos")

    assert result.success is False
    assert "rate limit" in result.error.lower()


@pytest.mark.asyncio
async def test_invalid_query_422_returns_helpful_error(monkeypatch):
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token="tok"))

    with _patch_get({}, status_code=422):
        tool = GitHubTool()
        result = await tool.execute(query=":::invalid:::", search_type="repos")

    assert result.success is False
    assert "invalid" in result.error.lower()


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_github_registered_in_registry():
    registry = get_registry()
    if not registry.is_registered("github_search"):
        registry.register(GitHubTool())
    assert registry.is_registered("github_search")


def test_to_openai_tools_includes_github():
    registry = get_registry()
    if not registry.is_registered("github_search"):
        registry.register(GitHubTool())
    tool_names = [t["function"]["name"] for t in registry.to_openai_tools()]
    assert "github_search" in tool_names


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_repo_search():
    tool = GitHubTool()
    result = await tool.execute(
        query="fastapi language:python", search_type="repos", max_results=3
    )
    assert result.success is True
    for repo in result.result["results"]:
        assert repo["stars"] >= 0
        assert repo["full_name"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_issue_search():
    tool = GitHubTool()
    result = await tool.execute(
        query="repo:tiangolo/fastapi", search_type="issues", state="open", max_results=3
    )
    assert result.success is True
    assert result.result["returned_count"] >= 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_unauthenticated_repo_search(monkeypatch):
    """Public repo search must work even without a token."""
    monkeypatch.setattr("tools.github_tool.get_settings", lambda: _settings(token=None))
    tool = GitHubTool()
    result = await tool.execute(query="requests", search_type="repos", max_results=3)
    assert result.success is True
    assert result.result["authenticated"] is False


# ---------------------------------------------------------------------------
# Settings fixture helper
# ---------------------------------------------------------------------------


def _settings(token: str | None):
    s = MagicMock()
    s.GITHUB_TOKEN = token
    s.GITHUB_API_BASE = "https://api.github.com"
    return s
