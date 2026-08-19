"""Unit tests for GoogleTokenManager."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tools.exceptions import ToolExecutionError
from tools.google_auth import GoogleTokenManager


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_manager(
    client_id: str | None = "cid",
    client_secret: str | None = "csecret",
    refresh_token: str | None = "rtoken",
    access_token: str | None = None,
) -> GoogleTokenManager:
    """Build a GoogleTokenManager bypassing lru_cache singleton."""
    manager = GoogleTokenManager.__new__(GoogleTokenManager)
    manager._client_id = client_id
    manager._client_secret = client_secret
    manager._redirect_uri = "http://localhost:8000/auth/google/callback"
    manager._access_token = access_token
    manager._refresh_token = refresh_token
    manager._token_expiry = None
    return manager


def _mock_http_response(json_data: dict, status_code: int = 200) -> MagicMock:
    mock = MagicMock()
    mock.status_code = status_code
    mock.json.return_value = json_data
    mock.text = str(json_data)
    return mock


# ---------------------------------------------------------------------------
# is_configured
# ---------------------------------------------------------------------------


def test_is_configured_true():
    manager = _make_manager()
    assert manager.is_configured() is True


def test_is_configured_false_missing_refresh():
    manager = _make_manager(refresh_token=None)
    assert manager.is_configured() is False


def test_is_configured_false_missing_client_id():
    manager = _make_manager(client_id=None)
    assert manager.is_configured() is False


def test_is_configured_false_missing_client_secret():
    manager = _make_manager(client_secret=None)
    assert manager.is_configured() is False


# ---------------------------------------------------------------------------
# get_access_token — cached path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_access_token_uses_cached():
    """If token is valid and not near expiry, no HTTP call is made."""
    manager = _make_manager(access_token="valid_token")
    manager._token_expiry = datetime.now(timezone.utc) + timedelta(hours=1)

    with patch.object(manager, "_refresh_access_token", new_callable=AsyncMock) as mock_refresh:
        token = await manager.get_access_token()

    assert token == "valid_token"
    mock_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_get_access_token_refreshes_when_expired():
    """If token is expired, _refresh_access_token is called and new token returned."""
    manager = _make_manager(access_token="old_token")
    manager._token_expiry = datetime.now(timezone.utc) - timedelta(hours=1)

    async def mock_refresh():
        manager._access_token = "new_token"
        manager._token_expiry = datetime.now(timezone.utc) + timedelta(hours=1)
        return "new_token"

    with patch.object(manager, "_refresh_access_token", side_effect=mock_refresh):
        token = await manager.get_access_token()

    assert token == "new_token"


@pytest.mark.asyncio
async def test_get_access_token_refreshes_when_no_expiry():
    """If token exists but expiry is None, it should still refresh."""
    manager = _make_manager(access_token="old_token")
    manager._token_expiry = None

    async def mock_refresh():
        return "new_token"

    with patch.object(manager, "_refresh_access_token", side_effect=mock_refresh):
        token = await manager.get_access_token()

    assert token == "new_token"


# ---------------------------------------------------------------------------
# _refresh_access_token
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_refresh_failure_raises_tool_execution_error():
    """HTTP 400 from token endpoint should raise ToolExecutionError."""
    manager = _make_manager()

    mock_response = _mock_http_response({"error": "invalid_grant"}, status_code=400)

    with patch("tools.google_auth.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        with pytest.raises(ToolExecutionError) as exc_info:
            await manager._refresh_access_token()

    assert "400" in str(exc_info.value) or "refresh" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_refresh_success_stores_token():
    """Successful refresh stores new access_token and expiry."""
    manager = _make_manager()

    mock_response = _mock_http_response(
        {"access_token": "fresh_token", "expires_in": 3600},
        status_code=200,
    )

    with patch("tools.google_auth.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        token = await manager._refresh_access_token()

    assert token == "fresh_token"
    assert manager._access_token == "fresh_token"
    assert manager._token_expiry is not None


# ---------------------------------------------------------------------------
# get_auth_url
# ---------------------------------------------------------------------------


def test_get_auth_url_contains_scopes():
    manager = _make_manager()
    scopes = [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/calendar.readonly",
    ]
    url = manager.get_auth_url(scopes)

    assert "gmail.readonly" in url
    assert "calendar.readonly" in url
    assert "accounts.google.com" in url
    assert "response_type=code" in url


def test_get_auth_url_contains_client_id():
    manager = _make_manager(client_id="my_client_id")
    url = manager.get_auth_url(["https://www.googleapis.com/auth/gmail.readonly"])
    assert "my_client_id" in url


# ---------------------------------------------------------------------------
# exchange_code
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_exchange_code_returns_tokens():
    """Successful code exchange returns access_token and refresh_token."""
    manager = _make_manager()

    mock_response = _mock_http_response(
        {
            "access_token": "access_abc",
            "refresh_token": "refresh_xyz",
            "expires_in": 3600,
        },
        status_code=200,
    )

    with patch("tools.google_auth.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        tokens = await manager.exchange_code("auth_code_123")

    assert tokens["access_token"] == "access_abc"
    assert tokens["refresh_token"] == "refresh_xyz"
    assert tokens["expires_in"] == 3600


@pytest.mark.asyncio
async def test_exchange_code_failure_raises_tool_execution_error():
    """HTTP error during code exchange should raise ToolExecutionError."""
    manager = _make_manager()

    mock_response = _mock_http_response({"error": "invalid_code"}, status_code=400)

    with patch("tools.google_auth.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        with pytest.raises(ToolExecutionError):
            await manager.exchange_code("bad_code")


# ---------------------------------------------------------------------------
# Integration tests (require GOOGLE_REFRESH_TOKEN in env)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_gmail_search():
    """Live Gmail search — requires GOOGLE_REFRESH_TOKEN set."""
    from tools.gmail_tool import GmailTool

    tool = GmailTool()
    result = await tool.execute(query="is:unread", max_results=5)
    assert result.success is True
    for msg in result.result["messages"]:
        assert msg["subject"] is not None
        assert msg["sender"] is not None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_calendar_fetch():
    """Live Calendar fetch — requires GOOGLE_REFRESH_TOKEN set."""
    from tools.calendar_tool import GoogleCalendarTool

    tool = GoogleCalendarTool()
    result = await tool.execute(max_results=5)
    assert result.success is True
    assert "events" in result.result
    assert "time_min" in result.result
    assert "time_max" in result.result


@pytest.mark.integration
@pytest.mark.asyncio
async def test_auth_status_endpoint():
    """GET /auth/status returns google_configured=True when tokens set."""
    from httpx import AsyncClient
    from main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.get("/api/v1/auth/status")

    assert response.status_code == 200
    data = response.json()
    assert data["google_configured"] is True
