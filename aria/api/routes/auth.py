"""Google OAuth2 consent flow endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict

from core.logger import get_logger
from tools.google_auth import get_token_manager
from tools.registry import get_registry

logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["Auth"])

_GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
_SCOPES = [_GMAIL_SCOPE, _CALENDAR_SCOPE]


class GoogleAuthEntryResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "auth_url": "https://accounts.google.com/o/oauth2/v2/auth?client_id=...",
            }
        }
    )

    auth_url: str


class GoogleAuthCallbackResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "Authorization successful",
                "access_token": "ya29.a0AbC...",
                "refresh_token": "1//0gAbC...",
                "instruction": "Copy GOOGLE_REFRESH_TOKEN to your .env file to persist authorization",
            }
        }
    )

    message: str
    access_token: str | None
    refresh_token: str | None
    instruction: str


class AuthStatusResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "google_configured": True,
                "has_access_token": True,
                "has_refresh_token": True,
                "gmail_tool_ready": True,
                "calendar_tool_ready": True,
            }
        }
    )

    google_configured: bool
    has_access_token: bool
    has_refresh_token: bool
    gmail_tool_ready: bool
    calendar_tool_ready: bool


@router.get("/google", response_model=GoogleAuthEntryResponse)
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


@router.get("/google/callback", response_model=GoogleAuthCallbackResponse)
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


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status() -> AuthStatusResponse:
    """
    Returns current Google auth configuration state and tool readiness.
    """
    token_manager = get_token_manager()
    registry = get_registry()

    configured = token_manager.is_configured()
    has_access = bool(token_manager._access_token)
    has_refresh = bool(token_manager._refresh_token)

    return AuthStatusResponse(
        google_configured=configured,
        has_access_token=has_access,
        has_refresh_token=has_refresh,
        gmail_tool_ready=configured and registry.is_registered("gmail_search"),
        calendar_tool_ready=configured and registry.is_registered("google_calendar"),
    )
