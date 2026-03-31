"""Shared Google OAuth2 token manager used by Gmail and Calendar tools."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import urlencode

import httpx

from core.config import get_settings
from core.logger import get_logger
from tools.exceptions import ToolExecutionError

logger = get_logger(__name__)


class GoogleTokenManager:
    """
    Manages Google OAuth2 token lifecycle.
    Stores access + refresh tokens from config.
    Auto-refreshes access token when expired using refresh token.
    """

    TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
    AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"

    def __init__(self) -> None:
        settings = get_settings()
        self._client_id = settings.GOOGLE_CLIENT_ID
        self._client_secret = settings.GOOGLE_CLIENT_SECRET
        self._redirect_uri = settings.GOOGLE_REDIRECT_URI or "http://localhost:8000/api/v1/auth/google/callback"
        self._access_token = settings.GOOGLE_ACCESS_TOKEN
        self._refresh_token = settings.GOOGLE_REFRESH_TOKEN
        self._token_expiry: datetime | None = None

    def is_configured(self) -> bool:
        """Returns True if minimum credentials are present to make API calls."""
        return bool(self._client_id and self._client_secret and self._refresh_token)

    async def get_access_token(self) -> str:
        """
        Returns a valid access token.
        If current token is expired or missing, refreshes via refresh_token grant.
        Raises ToolExecutionError if refresh fails.
        """
        if self._access_token and self._token_expiry:
            expiry = self._token_expiry
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) < expiry - timedelta(seconds=60):
                return self._access_token
        return await self._refresh_access_token()

    async def _refresh_access_token(self) -> str:
        """
        POST to TOKEN_ENDPOINT with grant_type=refresh_token.
        Stores new access_token + expiry in memory.
        Returns new access token string.
        Raises ToolExecutionError on failure.
        """
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                self.TOKEN_ENDPOINT,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )

        if response.status_code != 200:
            raise ToolExecutionError(
                "google_auth",
                f"Token refresh failed (HTTP {response.status_code}): {response.text[:200]}",
            )

        data = response.json()
        self._access_token = data["access_token"]
        expires_in = data.get("expires_in", 3600)
        self._token_expiry = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        logger.info("Google access token refreshed", extra={"expires_in": expires_in})
        return self._access_token

    def get_auth_url(self, scopes: list[str]) -> str:
        """
        Builds the Google OAuth2 consent URL for the given scopes.
        Used by the /auth/google endpoint.
        Returns the full authorization URL string.
        """
        params = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "prompt": "consent",
        }
        return f"{self.AUTH_ENDPOINT}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> dict:
        """
        Exchange authorization code for access + refresh tokens.
        POST to TOKEN_ENDPOINT with grant_type=authorization_code.
        Returns {"access_token": ..., "refresh_token": ..., "expires_in": ...}
        Called by the /auth/google/callback endpoint.
        """
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                self.TOKEN_ENDPOINT,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": self._redirect_uri,
                },
            )

        if response.status_code != 200:
            raise ToolExecutionError(
                "google_auth",
                f"Code exchange failed (HTTP {response.status_code}): {response.text[:200]}",
            )

        data = response.json()
        self._access_token = data.get("access_token")
        if data.get("refresh_token"):
            self._refresh_token = data["refresh_token"]
        expires_in = data.get("expires_in", 3600)
        self._token_expiry = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        logger.info("Google OAuth2 tokens obtained successfully")
        return {
            "access_token": data.get("access_token"),
            "refresh_token": data.get("refresh_token"),
            "expires_in": expires_in,
        }


@lru_cache(maxsize=1)
def get_token_manager() -> GoogleTokenManager:
    """Return the shared GoogleTokenManager singleton."""
    return GoogleTokenManager()
