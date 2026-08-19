"""Unit and integration tests for tools/web_search.py.

All unit tests mock httpx — zero real API calls.
Integration tests are marked @pytest.mark.integration and skipped when
TAVILY_API_KEY (or SERPER_API_KEY for the Serper test) is absent.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tools.base import ToolResult
from tools.exceptions import ToolExecutionError
from tools.registry import ToolRegistry
from tools.web_search import WebSearchTool, WebSearchResponse, WebSearchResult, _extract_domain

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

MOCK_TAVILY_RESPONSE = {
    "results": [
        {
            "title": "Test Result",
            "url": "https://example.com/article",
            "content": "This is a snippet about the topic.",
            "score": 0.95,
            "published_date": "2025-01-01",
        }
    ]
}

MOCK_SERPER_RESPONSE = {
    "organic": [
        {
            "title": "Serper Result",
            "link": "https://example.org/page",
            "snippet": "A serper snippet.",
            "date": "Jan 1, 2025",
        }
    ]
}


def _settings(tavily: str | None = None, serper: str | None = None):
    """Return a SimpleNamespace that mimics the fields WebSearchTool reads."""
    return SimpleNamespace(TAVILY_API_KEY=tavily, SERPER_API_KEY=serper)


def _mock_http(status: int, body: dict):
    """Build a mock httpx response and the async context manager wrapping it."""
    mock_response = MagicMock()
    mock_response.status_code = status
    mock_response.json.return_value = body
    mock_response.text = str(body)

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    return mock_client


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------

def test_web_search_schema():
    tool = WebSearchTool()
    assert tool.name == "web_search"
    assert len(tool.parameters) == 4


def test_search_depth_enum():
    tool = WebSearchTool()
    depth_param = next(p for p in tool.parameters if p.name == "search_depth")
    assert depth_param.enum == ["basic", "advanced"]


# ---------------------------------------------------------------------------
# No-key tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_no_api_keys(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings())
    tool = WebSearchTool()
    result = await tool.execute(query="AI news", max_results=5, include_answer=False, search_depth="basic")
    assert result.success is False
    assert result.error is not None
    assert "TAVILY_API_KEY" in result.error or "web search" in result.error.lower()


# ---------------------------------------------------------------------------
# Tavily success path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_tavily_success(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        tool = WebSearchTool()
        result = await tool.execute(query="AI news", max_results=5, include_answer=False, search_depth="basic")

    assert result.success is True
    assert result.result["provider_used"] == "tavily"
    assert len(result.result["results"]) == 1


@pytest.mark.asyncio
async def test_result_mapping_tavily(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        tool = WebSearchTool()
        result = await tool.execute(query="test", max_results=5, include_answer=False, search_depth="basic")

    r = result.result["results"][0]
    assert r["title"] == "Test Result"
    assert r["url"] == "https://example.com/article"
    assert r["snippet"] == "This is a snippet about the topic."
    assert r["score"] == 0.95
    assert r["published"] == "2025-01-01"


def test_source_domain_extracted():
    assert _extract_domain("https://example.com/article") == "example.com"
    assert _extract_domain("https://www.bbc.co.uk/news") == "bbc.co.uk"


@pytest.mark.asyncio
async def test_source_domain_in_result(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await WebSearchTool().execute(query="test", max_results=5, include_answer=False, search_depth="basic")

    assert result.result["results"][0]["source"] == "example.com"


# ---------------------------------------------------------------------------
# max_results clamping
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_max_results_clamped(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        await WebSearchTool().execute(query="test", max_results=50, include_answer=False, search_depth="basic")

    call_json = mock_client.post.call_args.kwargs.get("json", {})
    assert call_json.get("max_results") == 10


# ---------------------------------------------------------------------------
# include_answer forwarded to Tavily
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_include_answer_passed_to_tavily(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        await WebSearchTool().execute(query="test", max_results=5, include_answer=True, search_depth="basic")

    call_json = mock_client.post.call_args.kwargs.get("json", {})
    assert call_json.get("include_answer") is True


# ---------------------------------------------------------------------------
# Fallback: Tavily → Serper
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tavily_fallback_to_serper(monkeypatch):
    monkeypatch.setattr(
        "tools.web_search.get_settings",
        lambda: _settings(tavily="tv-key", serper="sp-key"),
    )

    serper_response = WebSearchResponse(
        query="test",
        results=[
            WebSearchResult(title="S", url="https://example.org/p", snippet="snip")
        ],
        total_returned=1,
        provider_used="serper",
        search_ms=10,
    )

    tool = WebSearchTool()
    with patch.object(
        tool,
        "_search_tavily",
        side_effect=ToolExecutionError("web_search", "Tavily 500"),
    ):
        with patch.object(tool, "_search_serper", return_value=serper_response) as mock_serper:
            result = await tool.execute(query="test", max_results=5, include_answer=False, search_depth="basic")

    assert result.success is True
    assert result.result["provider_used"] == "serper"
    mock_serper.assert_called_once()


@pytest.mark.asyncio
async def test_serper_only_when_no_tavily_key(monkeypatch):
    monkeypatch.setattr(
        "tools.web_search.get_settings",
        lambda: _settings(serper="sp-key"),
    )

    serper_response = WebSearchResponse(
        query="test",
        results=[
            WebSearchResult(title="S", url="https://example.org/p", snippet="snip")
        ],
        total_returned=1,
        provider_used="serper",
        search_ms=10,
    )

    tool = WebSearchTool()
    with patch.object(tool, "_search_serper", return_value=serper_response) as mock_serper:
        with patch.object(tool, "_search_tavily") as mock_tavily:
            result = await tool.execute(query="test", max_results=5, include_answer=False, search_depth="basic")

    assert result.success is True
    mock_tavily.assert_not_called()
    mock_serper.assert_called_once()


# ---------------------------------------------------------------------------
# Serper success path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_serper_success(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(serper="sp-key"))

    mock_client = _mock_http(200, MOCK_SERPER_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await WebSearchTool().execute(query="news", max_results=5, include_answer=False, search_depth="basic")

    assert result.success is True
    assert result.result["provider_used"] == "serper"


@pytest.mark.asyncio
async def test_result_mapping_serper(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(serper="sp-key"))

    mock_client = _mock_http(200, MOCK_SERPER_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await WebSearchTool().execute(query="news", max_results=5, include_answer=False, search_depth="basic")

    r = result.result["results"][0]
    assert r["title"] == "Serper Result"
    assert r["url"] == "https://example.org/page"
    assert r["snippet"] == "A serper snippet."
    assert r["published"] == "Jan 1, 2025"
    assert r["score"] is None
    assert r["source"] == "example.org"


# ---------------------------------------------------------------------------
# Both providers fail
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_both_providers_fail_returns_error(monkeypatch):
    monkeypatch.setattr(
        "tools.web_search.get_settings",
        lambda: _settings(tavily="tv-key", serper="sp-key"),
    )

    tool = WebSearchTool()
    with patch.object(
        tool, "_search_tavily", side_effect=ToolExecutionError("web_search", "500")
    ):
        with patch.object(
            tool, "_search_serper", side_effect=ToolExecutionError("web_search", "503")
        ):
            result = await tool.execute(query="test", max_results=5, include_answer=False, search_depth="basic")

    assert result.success is False
    assert result.error is not None


# ---------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_tool_result_metadata(monkeypatch):
    monkeypatch.setattr("tools.web_search.get_settings", lambda: _settings(tavily="tv-key"))

    mock_client = _mock_http(200, MOCK_TAVILY_RESPONSE)
    with patch("tools.web_search.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await WebSearchTool().execute(query="AI news", max_results=5, include_answer=False, search_depth="basic")

    assert "provider" in result.metadata
    assert "query" in result.metadata
    assert result.metadata["query"] == "AI news"
    assert result.metadata["provider"] == "tavily"


# ---------------------------------------------------------------------------
# Registry integration
# ---------------------------------------------------------------------------

def test_registered_in_registry():
    r = ToolRegistry()
    r.register(WebSearchTool())
    assert r.is_registered("web_search") is True


def test_tool_appears_in_openai_format():
    r = ToolRegistry()
    r.register(WebSearchTool())
    openai_tools = r.to_openai_tools()
    names = [t["function"]["name"] for t in openai_tools]
    assert "web_search" in names
    entry = next(t for t in openai_tools if t["function"]["name"] == "web_search")
    assert entry["type"] == "function"
    assert "query" in entry["function"]["parameters"]["properties"]


# ---------------------------------------------------------------------------
# Integration tests — skipped unless keys are present in env
# ---------------------------------------------------------------------------

@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("TAVILY_API_KEY"),
    reason="TAVILY_API_KEY not set; skipping live Tavily test",
)
@pytest.mark.asyncio
async def test_live_tavily_search():
    tool = WebSearchTool()
    result = await tool.execute(
        query="latest AI news", max_results=3, include_answer=False, search_depth="basic"
    )
    assert result.success is True, result.error
    results = result.result["results"]
    assert len(results) > 0
    for r in results:
        assert r["title"]
        assert r["url"]


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("SERPER_API_KEY"),
    reason="SERPER_API_KEY not set; skipping live Serper test",
)
@pytest.mark.asyncio
async def test_live_serper_search():
    tool = WebSearchTool()
    # Force serper by patching settings with no Tavily key
    with patch(
        "tools.web_search.get_settings",
        return_value=_settings(serper=os.environ["SERPER_API_KEY"]),
    ):
        result = await tool.execute(
            query="Python 3.13 features", max_results=3, include_answer=False, search_depth="basic"
        )
    assert result.success is True, result.error
    assert result.result["provider_used"] == "serper"
    assert len(result.result["results"]) > 0
