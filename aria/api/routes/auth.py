"""Google OAuth2 consent flow endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from core.logger import get_logger
from tools.google_auth import get_token_manager
from tools.registry import get_registry

logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Auth"])

_GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
_SCOPES = [_GMAIL_SCOPE, _CALENDAR_SCOPE]


@router.get("/google")
async def google_auth_entry(redirect: bool = False):
    """
    Entry point for OAuth2 consent flow.
    Builds consent URL with Gmail and Calendar read-only scopes.
    Returns {"auth_url": "..."} as JSON, or redirects if ?redirect=true.
    """
    token_manager = get_token_manager()
    auth_url = token_manager.get_auth_url(_SCOPES)

    if redirect:
        return RedirectResponse(url=auth_url)

    return {"auth_url": auth_url}


@router.get("/google/callback")
async def google_auth_callback(code: str, state: str | None = None):
    """
    OAuth2 callback — exchanges authorization code for tokens.
    Returns tokens so developer can paste GOOGLE_REFRESH_TOKEN into .env.
    In production this would persist tokens to a database.
    """
    token_manager = get_token_manager()
    tokens = await token_manager.exchange_code(code)
    logger.info("Google OAuth2 tokens obtained successfully")

    return {
        "message": "Authorization successful",
        "access_token": tokens.get("access_token"),
        "refresh_token": tokens.get("refresh_token"),
        "instruction": (
            "Copy GOOGLE_REFRESH_TOKEN to your .env file to persist authorization"
        ),
    }


@router.get("/status")
async def auth_status():
    """
    Returns current Google auth configuration state and tool readiness.
    """
    token_manager = get_token_manager()
    registry = get_registry()

    configured = token_manager.is_configured()
    has_access = bool(token_manager._access_token)
    has_refresh = bool(token_manager._refresh_token)

    return {
        "google_configured": configured,
        "has_access_token": has_access,
        "has_refresh_token": has_refresh,
        "gmail_tool_ready": configured and registry.is_registered("gmail_search"),
        "calendar_tool_ready": configured and registry.is_registered("google_calendar"),
    }
