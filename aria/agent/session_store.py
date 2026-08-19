"""In-memory chat session store with sliding-window history trimming."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from uuid import uuid4

from core.config import get_settings

from agent.models import SessionDetail, SessionMessage, SessionSummary


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class InMemorySessionStore:
    """Stores conversation history by session_id and trims to configured limits."""

    def __init__(
        self,
        *,
        max_messages: int,
        max_tokens: int,
        ttl_seconds: int,
    ) -> None:
        self.max_messages = max_messages
        self.max_tokens = max_tokens
        self.ttl_seconds = ttl_seconds
        self._sessions: dict[str, SessionDetail] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def create_session(self, session_id: str | None = None) -> SessionDetail:
        with self._lock:
            self._evict_expired_locked()
            resolved_id = session_id or str(uuid4())
            existing = self._sessions.get(resolved_id)
            if existing is not None:
                return existing
            created = now_utc()
            record = SessionDetail(
                session_id=resolved_id,
                created_at=created,
                updated_at=created,
                message_count=0,
                approx_tokens=0,
                messages=[],
            )
            self._sessions[resolved_id] = record
            return record

    def get_session(self, session_id: str) -> SessionDetail | None:
        with self._lock:
            self._evict_expired_locked()
            return self._sessions.get(session_id)

    def list_sessions(self, limit: int = 50) -> list[SessionSummary]:
        with self._lock:
            self._evict_expired_locked()
            ordered = sorted(
                self._sessions.values(),
                key=lambda item: item.updated_at,
                reverse=True,
            )
            return [
                SessionSummary(
                    session_id=item.session_id,
                    created_at=item.created_at,
                    updated_at=item.updated_at,
                    message_count=item.message_count,
                    approx_tokens=item.approx_tokens,
                )
                for item in ordered[: max(limit, 0)]
            ]

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            self._evict_expired_locked()
            return self._sessions.pop(session_id, None) is not None

    # ------------------------------------------------------------------
    # Message operations
    # ------------------------------------------------------------------

    def get_messages(self, session_id: str) -> list[dict[str, str]]:
        with self._lock:
            self._evict_expired_locked()
            session = self._sessions.get(session_id)
            if session is None:
                return []
            return [
                {"role": message.role, "content": message.content}
                for message in session.messages
            ]

    def append_turn(self, session_id: str, user_message: str, assistant_message: str) -> SessionDetail:
        with self._lock:
            self._evict_expired_locked()
            session = self._sessions.get(session_id) or self.create_session(session_id)

            session.messages.append(SessionMessage(role="user", content=user_message))
            session.messages.append(SessionMessage(role="assistant", content=assistant_message))
            self._trim_locked(session)
            return session

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _trim_locked(self, session: SessionDetail) -> None:
        if self.max_messages > 0 and len(session.messages) > self.max_messages:
            session.messages = session.messages[-self.max_messages :]

        if self.max_tokens > 0:
            while len(session.messages) > 1 and self._approx_tokens(session.messages) > self.max_tokens:
                session.messages.pop(0)

        session.updated_at = now_utc()
        session.message_count = len(session.messages)
        session.approx_tokens = self._approx_tokens(session.messages)

    @staticmethod
    def _approx_tokens(messages: list[SessionMessage]) -> int:
        if not messages:
            return 0
        serialized = [message.model_dump(mode="json") for message in messages]
        chars = len(json.dumps(serialized, ensure_ascii=False))
        return max(chars // 4, 1)

    def _evict_expired_locked(self) -> None:
        if self.ttl_seconds <= 0:
            return

        now = now_utc()
        expired_ids = [
            session_id
            for session_id, session in self._sessions.items()
            if (now - session.updated_at).total_seconds() > self.ttl_seconds
        ]
        for session_id in expired_ids:
            self._sessions.pop(session_id, None)


_session_store: InMemorySessionStore | None = None


def get_session_store() -> InMemorySessionStore:
    """Return singleton in-memory session store configured from settings."""
    global _session_store
    if _session_store is None:
        settings = get_settings()
        _session_store = InMemorySessionStore(
            max_messages=settings.SESSION_MAX_MESSAGES,
            max_tokens=settings.SESSION_MAX_TOKENS,
            ttl_seconds=settings.SESSION_TTL_SECONDS,
        )
    return _session_store
