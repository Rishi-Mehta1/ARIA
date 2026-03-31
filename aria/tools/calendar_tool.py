"""Google Calendar MCP tool — fetches events via the Calendar REST API."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import httpx
from pydantic import BaseModel

from core.logger import get_logger
from tools.base import BaseTool, ToolParameter, ToolResult
from tools.google_auth import get_token_manager

logger = get_logger(__name__)

_CALENDAR_BASE = "https://www.googleapis.com/calendar/v3/calendars"
_HTTP_TIMEOUT = 20.0


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class CalendarEvent(BaseModel):
    event_id: str
    title: str
    description: str | None
    start: str
    end: str
    location: str | None
    attendees: list[str]
    organizer: str
    status: str
    meeting_url: str | None
    calendar_id: str


class CalendarResponse(BaseModel):
    time_min: str
    time_max: str
    events: list[CalendarEvent]
    total_returned: int
    calendar_id: str


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class GoogleCalendarTool(BaseTool):
    """Google Calendar event fetcher via the Calendar REST API."""

    @property
    def name(self) -> str:
        return "google_calendar"

    @property
    def description(self) -> str:
        return (
            "Fetches Google Calendar events within a time range. "
            "Use when the user asks about meetings, schedule, availability, upcoming events, or appointments. "
            "Returns structured event data with title, time, attendees, location, and meeting links. "
            "Supports fetching from a specific calendar or the primary calendar. "
            "Do NOT use for email queries — use gmail_search for those."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="time_min",
                type="string",
                description="Start of time range — ISO 8601 string e.g. '2025-01-01T00:00:00Z'. Defaults to now.",
                required=False,
                default=None,
            ),
            ToolParameter(
                name="time_max",
                type="string",
                description="End of time range — ISO 8601 string. Defaults to 7 days from now.",
                required=False,
                default=None,
            ),
            ToolParameter(
                name="max_results",
                type="integer",
                description="Max events to return (default 10, max 50)",
                required=False,
                default=10,
            ),
            ToolParameter(
                name="calendar_id",
                type="string",
                description="Calendar ID to query. Use 'primary' for main calendar.",
                required=False,
                default="primary",
            ),
            ToolParameter(
                name="search_query",
                type="string",
                description="Optional text search within event titles and descriptions.",
                required=False,
                default=None,
            ),
        ]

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
                    "Google Calendar not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, "
                    "GOOGLE_REFRESH_TOKEN in .env. Then visit GET /auth/google to authorize."
                ),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )

        now = datetime.now(timezone.utc)
        time_min: str = kwargs.get("time_min") or now.isoformat().replace("+00:00", "Z")
        time_max: str = kwargs.get("time_max") or (now + timedelta(days=7)).isoformat().replace("+00:00", "Z")
        max_results: int = min(int(kwargs.get("max_results", 10)), 50)
        calendar_id: str = kwargs.get("calendar_id") or "primary"
        search_query: str | None = kwargs.get("search_query")

        try:
            token = await token_manager.get_access_token()
            events = await self._fetch_events(
                token, calendar_id, time_min, time_max, max_results, search_query
            )

            days_range = (
                datetime.fromisoformat(time_max.rstrip("Z"))
                - datetime.fromisoformat(time_min.rstrip("Z"))
            ).days

            response = CalendarResponse(
                time_min=time_min,
                time_max=time_max,
                events=events,
                total_returned=len(events),
                calendar_id=calendar_id,
            )

            return ToolResult(
                tool_name=self.name,
                success=True,
                result=response.model_dump(),
                execution_ms=int((time.monotonic() - t0) * 1000),
                metadata={"calendar_id": calendar_id, "days_range": days_range},
            )

        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )

    async def _fetch_events(
        self,
        token: str,
        calendar_id: str,
        time_min: str,
        time_max: str,
        max_results: int,
        search_query: str | None,
    ) -> list[CalendarEvent]:
        """GET calendar events, handle 401 with one token refresh retry."""
        params: dict = {
            "timeMin": time_min,
            "timeMax": time_max,
            "maxResults": max_results,
            "singleEvents": "true",
            "orderBy": "startTime",
        }
        if search_query:
            params["q"] = search_query

        url = f"{_CALENDAR_BASE}/{calendar_id}/events"

        async def _do_request(auth_token: str) -> httpx.Response:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                return await client.get(
                    url,
                    params=params,
                    headers={"Authorization": f"Bearer {auth_token}"},
                )

        response = await _do_request(token)

        if response.status_code == 401:
            # Attempt one refresh and retry
            token_manager = get_token_manager()
            new_token = await token_manager._refresh_access_token()
            response = await _do_request(new_token)
            if response.status_code == 401:
                raise RuntimeError("Google Calendar: unauthorized after token refresh. Re-authorize via /auth/google.")

        if response.status_code != 200:
            raise RuntimeError(
                f"Calendar events fetch failed (HTTP {response.status_code}): {response.text[:200]}"
            )

        items = response.json().get("items", [])
        return [_parse_event(item, calendar_id) for item in items]


# ---------------------------------------------------------------------------
# Event parsing helper
# ---------------------------------------------------------------------------


def _parse_event(item: dict, calendar_id: str) -> CalendarEvent:
    """Map a raw Calendar API event item to CalendarEvent."""
    start_obj = item.get("start", {})
    end_obj = item.get("end", {})
    start = start_obj.get("dateTime") or start_obj.get("date", "")
    end = end_obj.get("dateTime") or end_obj.get("date", "")

    attendees = [a["email"] for a in item.get("attendees", []) if "email" in a]
    organizer = item.get("organizer", {}).get("email", "")

    # Extract Google Meet link from conferenceData
    meeting_url: str | None = None
    conference_data = item.get("conferenceData", {})
    for entry_point in conference_data.get("entryPoints", []):
        if entry_point.get("entryPointType") == "video":
            meeting_url = entry_point.get("uri")
            break

    return CalendarEvent(
        event_id=item.get("id", ""),
        title=item.get("summary", "(no title)"),
        description=item.get("description"),
        start=start,
        end=end,
        location=item.get("location"),
        attendees=attendees,
        organizer=organizer,
        status=item.get("status", "confirmed"),
        meeting_url=meeting_url,
        calendar_id=calendar_id,
    )
