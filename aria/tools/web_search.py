"""Web search tool — Tavily primary, Serper fallback."""

from __future__ import annotations

import time
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

from core.config import get_settings
from core.logger import get_logger
from tools.base import BaseTool, ToolParameter, ToolResult
from tools.exceptions import ToolExecutionError

logger = get_logger(__name__)

_TAVILY_URL = "https://api.tavily.com/search"
_SERPER_URL = "https://google.serper.dev/search"
_HTTP_TIMEOUT = 15.0


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class WebSearchResult(BaseModel):
    title: str
    url: str
    snippet: str
    score: float | None = None       # relevance score if provider returns it
    published: str | None = None     # date string if available
    source: str | None = None        # domain extracted from URL


class WebSearchResponse(BaseModel):
    query: str
    results: list[WebSearchResult]
    total_returned: int
    provider_used: str               # "tavily" | "serper" | "mock"
    search_ms: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_domain(url: str) -> str | None:
    """Return bare domain (no www) from a URL string, or None on failure."""
    try:
        netloc = urlparse(url).netloc
        return netloc.removeprefix("www.") or None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------

class WebSearchTool(BaseTool):
    """Web search via Tavily (primary) with Serper as automatic fallback."""

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Searches the web for current information using Tavily or Serper. "
            "Use this when the user asks about recent events, live data, news, "
            "or anything that may have changed after the knowledge cutoff. "
            "Returns structured results with title, snippet, URL, and source domain. "
            "Do NOT use for questions answerable from ingested documents — use RAG for those."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="query",
                type="string",
                description="The search query — be specific and concise",
                required=True,
            ),
            ToolParameter(
                name="max_results",
                type="integer",
                description="Number of results to return (default 5, max 10)",
                required=False,
                default=5,
            ),
            ToolParameter(
                name="include_answer",
                type="boolean",
                description=(
                    "If True, Tavily returns an AI-synthesized answer alongside results"
                ),
                required=False,
                default=False,
            ),
            ToolParameter(
                name="search_depth",
                type="string",
                description="'basic' for fast results, 'advanced' for deeper research",
                required=False,
                default="basic",
                enum=["basic", "advanced"],
            ),
        ]

    # ------------------------------------------------------------------
    # Provider implementations
    # ------------------------------------------------------------------

    async def _search_tavily(
        self,
        query: str,
        max_results: int,
        include_answer: bool,
        search_depth: str,
    ) -> WebSearchResponse:
        settings = get_settings()
        t0 = time.monotonic()

        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.post(
                _TAVILY_URL,
                json={
                    "query": query,
                    "max_results": max_results,
                    "include_answer": include_answer,
                    "search_depth": search_depth,
                },
                headers={"Authorization": f"Bearer {settings.TAVILY_API_KEY}"},
            )

        if response.status_code != 200:
            raise ToolExecutionError(
                "web_search",
                f"Tavily returned HTTP {response.status_code}: {response.text[:200]}",
            )

        data = response.json()
        results = [
            WebSearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                snippet=r.get("content", ""),
                score=r.get("score"),
                published=r.get("published_date"),
                source=_extract_domain(r.get("url", "")),
            )
            for r in data.get("results", [])
        ]
        return WebSearchResponse(
            query=query,
            results=results,
            total_returned=len(results),
            provider_used="tavily",
            search_ms=int((time.monotonic() - t0) * 1000),
        )

    async def _search_serper(self, query: str, max_results: int) -> WebSearchResponse:
        settings = get_settings()
        t0 = time.monotonic()

        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.post(
                _SERPER_URL,
                json={"q": query, "num": max_results},
                headers={
                    "X-API-KEY": settings.SERPER_API_KEY,
                    "Content-Type": "application/json",
                },
            )

        if response.status_code != 200:
            raise ToolExecutionError(
                "web_search",
                f"Serper returned HTTP {response.status_code}: {response.text[:200]}",
            )

        data = response.json()
        results = [
            WebSearchResult(
                title=r.get("title", ""),
                url=r.get("link", ""),
                snippet=r.get("snippet", ""),
                score=None,
                published=r.get("date"),
                source=_extract_domain(r.get("link", "")),
            )
            for r in data.get("organic", [])
        ]
        return WebSearchResponse(
            query=query,
            results=results,
            total_returned=len(results),
            provider_used="serper",
            search_ms=int((time.monotonic() - t0) * 1000),
        )

    # ------------------------------------------------------------------
    # execute()
    # ------------------------------------------------------------------

    async def execute(self, **kwargs) -> ToolResult:
        t0 = time.monotonic()
        query: str = kwargs["query"]
        max_results: int = min(int(kwargs.get("max_results", 5)), 10)
        include_answer: bool = bool(kwargs.get("include_answer", False))
        search_depth: str = kwargs.get("search_depth", "basic")

        settings = get_settings()
        tavily_key = settings.TAVILY_API_KEY
        serper_key = settings.SERPER_API_KEY

        if not tavily_key and not serper_key:
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=(
                    "No web search API key configured. "
                    "Set TAVILY_API_KEY or SERPER_API_KEY in .env"
                ),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )

        try:
            if tavily_key:
                try:
                    response = await self._search_tavily(
                        query, max_results, include_answer, search_depth
                    )
                except ToolExecutionError as exc:
                    logger.warning(
                        "Tavily failed, falling back to Serper",
                        extra={"error": str(exc)},
                    )
                    if serper_key:
                        response = await self._search_serper(query, max_results)
                    else:
                        raise
            else:
                response = await self._search_serper(query, max_results)

            return ToolResult(
                tool_name=self.name,
                success=True,
                result=response.model_dump(),
                execution_ms=int((time.monotonic() - t0) * 1000),
                metadata={"provider": response.provider_used, "query": query},
            )

        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )
