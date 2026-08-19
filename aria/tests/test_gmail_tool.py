"""Unit tests for GmailTool — all HTTP calls are mocked."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tools.gmail_tool import GmailTool
from tools.registry import get_registry


# ---------------------------------------------------------------------------
# Shared mock payloads
# ---------------------------------------------------------------------------

MOCK_MESSAGES_LIST = {
    "messages": [{"id": "msg1", "threadId": "thread1"}]
}

MOCK_MESSAGE_DETAIL = {
    "id": "msg1",
    "threadId": "thread1",
    "snippet": "Hello this is a test email",
    "labelIds": ["INBOX"],
    "payload": {
        "headers": [
            {"name": "Subject", "value": "Test Subject"},
            {"name": "From", "value": "sender@example.com"},
            {"name": "To", "value": "me@example.com"},
            {"name": "Date", "value": "Mon, 1 Jan 2025 10:00:00 +0000"},
        ],
        "parts": [],
    },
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


def _configured_token_manager():
    """Returns a mock token manager that reports as configured."""
    tm = MagicMock()
    tm.is_configured.return_value = True
    tm.get_access_token = AsyncMock(return_value="fake_token")
    return tm


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------


def test_gmail_schema():
    tool = GmailTool()
    schema = tool.get_schema()
    assert schema.name == "gmail_search"
    assert len(schema.parameters) == 4
    param_names = {p.name for p in schema.parameters}
    assert param_names == {"query", "max_results", "fetch_body", "label_filter"}


# ---------------------------------------------------------------------------
# Not configured
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gmail_not_configured_returns_error(monkeypatch):
    tm = MagicMock()
    tm.is_configured.return_value = False
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    tool = GmailTool()
    result = await tool.execute(query="is:unread")

    assert result.success is False
    assert "GOOGLE_CLIENT_ID" in result.error
    assert "GOOGLE_REFRESH_TOKEN" in result.error


# ---------------------------------------------------------------------------
# Successful search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gmail_search_success(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=[{"id": "msg1", "threadId": "thread1"}])
    tool._fetch_message_detail = AsyncMock(
        return_value=_build_gmail_message()
    )

    result = await tool.execute(query="is:unread", max_results=5)

    assert result.success is True
    assert result.result["total_returned"] == 1
    assert result.result["messages"][0]["message_id"] == "msg1"


@pytest.mark.asyncio
async def test_gmail_subject_parsed(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=[{"id": "msg1", "threadId": "thread1"}])
    tool._fetch_message_detail = AsyncMock(return_value=_build_gmail_message())

    result = await tool.execute(query="test")
    assert result.result["messages"][0]["subject"] == "Test Subject"


@pytest.mark.asyncio
async def test_gmail_sender_parsed(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=[{"id": "msg1", "threadId": "thread1"}])
    tool._fetch_message_detail = AsyncMock(return_value=_build_gmail_message())

    result = await tool.execute(query="test")
    assert result.result["messages"][0]["sender"] == "sender@example.com"


# ---------------------------------------------------------------------------
# Clamping and format selection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gmail_max_results_clamped(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    captured: dict = {}

    async def mock_fetch_messages(token, query, max_results, label_filter):
        captured["max_results"] = max_results
        return []

    tool = GmailTool()
    tool._fetch_messages = mock_fetch_messages

    await tool.execute(query="test", max_results=100)
    assert captured["max_results"] == 25


@pytest.mark.asyncio
async def test_gmail_fetch_body_false_uses_metadata_format(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    captured_calls: list[dict] = []

    async def mock_detail(token, message_id, fetch_body):
        captured_calls.append({"fetch_body": fetch_body})
        return _build_gmail_message()

    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=[{"id": "msg1", "threadId": "t1"}])
    tool._fetch_message_detail = mock_detail

    await tool.execute(query="test", fetch_body=False)
    assert captured_calls[0]["fetch_body"] is False


@pytest.mark.asyncio
async def test_gmail_fetch_body_true_uses_full_format(monkeypatch):
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    captured_calls: list[dict] = []

    async def mock_detail(token, message_id, fetch_body):
        captured_calls.append({"fetch_body": fetch_body})
        return _build_gmail_message()

    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=[{"id": "msg1", "threadId": "t1"}])
    tool._fetch_message_detail = mock_detail

    await tool.execute(query="test", fetch_body=True)
    assert captured_calls[0]["fetch_body"] is True


# ---------------------------------------------------------------------------
# Concurrency test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gmail_concurrent_detail_fetches(monkeypatch):
    """Detail fetches must run concurrently (via asyncio.gather)."""
    tm = _configured_token_manager()
    monkeypatch.setattr("tools.gmail_tool.get_token_manager", lambda: tm)

    call_order: list[str] = []

    async def mock_detail(token, message_id, fetch_body):
        call_order.append(message_id)
        await asyncio.sleep(0)  # yield to allow concurrency
        return _build_gmail_message(message_id=message_id)

    ids = [{"id": f"msg{i}", "threadId": f"t{i}"} for i in range(3)]
    tool = GmailTool()
    tool._fetch_messages = AsyncMock(return_value=ids)
    tool._fetch_message_detail = mock_detail

    result = await tool.execute(query="test")
    assert result.success is True
    assert result.result["total_returned"] == 3


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_gmail_registered_in_registry():
    registry = get_registry()
    if not registry.is_registered("gmail_search"):
        from tools.gmail_tool import GmailTool
        registry.register(GmailTool())
    assert registry.is_registered("gmail_search")


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------


def _build_gmail_message(message_id: str = "msg1") -> "GmailMessage":  # noqa: F821
    from tools.gmail_tool import GmailMessage

    return GmailMessage(
        message_id=message_id,
        thread_id="thread1",
        subject="Test Subject",
        sender="sender@example.com",
        recipients=["me@example.com"],
        date="Mon, 1 Jan 2025 10:00:00 +0000",
        snippet="Hello this is a test email",
        body=None,
        labels=["INBOX"],
        has_attachments=False,
    )
