"""Gmail MCP tool — searches inbox using the Gmail REST API."""

from __future__ import annotations

import asyncio
import base64
import time

import httpx
from pydantic import BaseModel

from core.logger import get_logger
from tools.base import BaseTool, ToolParameter, ToolResult
from tools.google_auth import get_token_manager

logger = get_logger(__name__)

_GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
_HTTP_TIMEOUT = 20.0


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class GmailMessage(BaseModel):
    message_id: str
    thread_id: str
    subject: str
    sender: str
    recipients: list[str]
    date: str
    snippet: str
    body: str | None
    labels: list[str]
    has_attachments: bool


class GmailSearchResponse(BaseModel):
    query: str
    messages: list[GmailMessage]
    total_returned: int
    next_page_token: str | None


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class GmailTool(BaseTool):
    """Gmail inbox search via Gmail REST API."""

    @property
    def name(self) -> str:
        return "gmail_search"

    @property
    def description(self) -> str:
        return (
            "Searches Gmail inbox for emails matching a query. "
            "Use when the user asks about emails, messages, or email threads. "
            "Returns structured email data with subject, sender, snippet, and optionally full body. "
            "Supports Gmail search syntax: from:, to:, subject:, has:attachment, after:, before:, is:unread. "
            "Do NOT use for calendar events — use google_calendar for scheduling queries."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="query",
                type="string",
                description="Gmail search query e.g. 'from:boss@company.com is:unread'",
                required=True,
            ),
            ToolParameter(
                name="max_results",
                type="integer",
                description="Max emails to return (default 10, max 25)",
                required=False,
                default=10,
            ),
            ToolParameter(
                name="fetch_body",
                type="boolean",
                description="If True, fetch full email body. If False, return snippet only. Slower when True.",
                required=False,
                default=False,
            ),
            ToolParameter(
                name="label_filter",
                type="string",
                description="Filter by label: 'INBOX', 'SENT', 'UNREAD', 'STARRED' etc.",
                required=False,
                default="INBOX",
            ),
        ]

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _fetch_messages(
        self,
        token: str,
        query: str,
        max_results: int,
        label_filter: str,
    ) -> list[dict]:
        """GET messages list — returns list of {id, threadId}."""
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(
                f"{_GMAIL_BASE}/messages",
                params={
                    "q": query,
                    "maxResults": max_results,
                    "labelIds": label_filter,
                },
                headers={"Authorization": f"Bearer {token}"},
            )

        if response.status_code != 200:
            raise RuntimeError(
                f"Gmail messages list failed (HTTP {response.status_code}): {response.text[:200]}"
            )

        return response.json().get("messages", [])

    async def _fetch_message_detail(
        self,
        token: str,
        message_id: str,
        fetch_body: bool,
    ) -> GmailMessage:
        """GET a single message and parse it into GmailMessage."""
        fmt = "full" if fetch_body else "metadata"
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(
                f"{_GMAIL_BASE}/messages/{message_id}",
                params={"format": fmt},
                headers={"Authorization": f"Bearer {token}"},
            )

        if response.status_code != 200:
            raise RuntimeError(
                f"Gmail message detail failed (HTTP {response.status_code}): {response.text[:200]}"
            )

        data = response.json()
        payload = data.get("payload", {})
        headers = {h["name"]: h["value"] for h in payload.get("headers", [])}

        subject = headers.get("Subject", "(no subject)")
        sender = headers.get("From", "")
        to_header = headers.get("To", "")
        recipients = [r.strip() for r in to_header.split(",") if r.strip()] if to_header else []
        date = headers.get("Date", "")
        snippet = data.get("snippet", "")
        label_ids: list[str] = data.get("labelIds", [])
        has_attachments = any(
            part.get("filename") for part in _iter_parts(payload)
        )

        body: str | None = None
        if fetch_body:
            body = _extract_body(payload)

        return GmailMessage(
            message_id=data["id"],
            thread_id=data.get("threadId", ""),
            subject=subject,
            sender=sender,
            recipients=recipients,
            date=date,
            snippet=snippet,
            body=body,
            labels=label_ids,
            has_attachments=has_attachments,
        )

    # ------------------------------------------------------------------
    # execute()
    # ------------------------------------------------------------------

    async def execute(self, **kwargs) -> ToolResult:
        t0 = time.monotonic()
        token_manager = get_token_manager()

        if not token_manager.is_configured():
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=(
                    "Gmail not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, "
                    "GOOGLE_REFRESH_TOKEN in .env. Then visit GET /auth/google to authorize."
                ),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )

        query: str = kwargs["query"]
        max_results: int = min(int(kwargs.get("max_results", 10)), 25)
        fetch_body: bool = bool(kwargs.get("fetch_body", False))
        label_filter: str = kwargs.get("label_filter", "INBOX")

        try:
            token = await token_manager.get_access_token()
            messages_list = await self._fetch_messages(token, query, max_results, label_filter)

            semaphore = asyncio.Semaphore(5)

            async def _fetch_with_sem(msg_id: str) -> GmailMessage:
                async with semaphore:
                    return await self._fetch_message_detail(token, msg_id, fetch_body)

            messages = await asyncio.gather(
                *[_fetch_with_sem(m["id"]) for m in messages_list]
            )

            # gather returns a tuple; convert to list
            message_list: list[GmailMessage] = list(messages)

            response = GmailSearchResponse(
                query=query,
                messages=message_list,
                total_returned=len(message_list),
                next_page_token=None,
            )

            return ToolResult(
                tool_name=self.name,
                success=True,
                result=response.model_dump(),
                execution_ms=int((time.monotonic() - t0) * 1000),
                metadata={"query": query, "fetch_body": fetch_body},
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
# Body extraction helpers
# ---------------------------------------------------------------------------


def _iter_parts(payload: dict):
    """Recursively yield all message parts."""
    yield payload
    for part in payload.get("parts", []):
        yield from _iter_parts(part)


def _decode_b64(data: str) -> str:
    """Decode URL-safe base64 Gmail body data."""
    padded = data.replace("-", "+").replace("_", "/")
    padded += "=" * (4 - len(padded) % 4)
    return base64.b64decode(padded).decode("utf-8", errors="replace")


def _extract_body(payload: dict) -> str | None:
    """Extract readable body from message payload. Prefer text/plain, fallback to text/html."""
    plain: str | None = None
    html: str | None = None

    for part in _iter_parts(payload):
        mime = part.get("mimeType", "")
        body_data = part.get("body", {}).get("data", "")
        if not body_data:
            continue
        if mime == "text/plain" and plain is None:
            plain = _decode_b64(body_data)
        elif mime == "text/html" and html is None:
            html = _decode_b64(body_data)

    return plain or html
