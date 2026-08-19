"""Pydantic models for the ARIA agent orchestration loop."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class AgentRequest(BaseModel):
    """Inbound request to the agent endpoint."""

    model_config = ConfigDict(
        frozen=False,
        json_schema_extra={
            "example": {
                "query": "Summarize what the architecture document says about PostgreSQL failover.",
                "session_id": "session-123",
                "max_iterations": 8,
                "doc_filters": {
                    "doc_ids": ["doc-123"],
                    "doc_types": ["txt"],
                    "filename": "architecture-notes",
                },
                "tools_override": ["rag_search", "graph_query"],
            }
        },
    )

    query: str = Field(min_length=1, description="The user's natural-language question")
    session_id: str | None = Field(default=None, description="Reserved for Phase 6.2 memory")
    max_iterations: int = Field(default=10, ge=1, le=30, description="Hard cap on tool-use loop iterations")
    doc_filters: ChatDocFilters | None = Field(
        default=None,
        description="Optional document filters applied to internal RAG retrieval",
    )
    tools_override: list[str] | None = Field(
        default=None,
        description="If set, restrict the agent to only these tool names",
    )


class ChatDocFilters(BaseModel):
    """Optional doc-scoping filters for chat agent calls."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "doc_ids": ["doc-123"],
                "doc_types": ["pdf"],
                "filename": "migration-plan",
            }
        }
    )

    doc_ids: list[str] | None = None
    doc_types: list[str] | None = None
    filename: str | None = None


class ChatRequest(BaseModel):
    """Master chat request contract for POST /chat."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "What are the key risks in this migration plan?",
                "session_id": "session-123",
                "doc_filters": {
                    "doc_ids": ["doc-123"],
                    "doc_types": ["pdf"],
                    "filename": "migration-plan",
                },
                "max_iterations": 10,
                "tools_override": ["rag_search", "fusion_search"],
            }
        }
    )

    message: str = Field(min_length=1, description="The user's natural-language message")
    session_id: str | None = Field(default=None, description="Conversation session identifier")
    doc_filters: ChatDocFilters | None = Field(
        default=None,
        description="Optional document filters applied to internal RAG retrieval",
    )
    max_iterations: int = Field(default=10, ge=1, le=30, description="Hard cap on tool-use loop iterations")
    tools_override: list[str] | None = Field(
        default=None,
        description="If set, restrict the agent to only these tool names",
    )


class ToolCallRecord(BaseModel):
    """Flat record of a single tool invocation for audit / debugging."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tool_name": "rag_search",
                "input": {"query": "What changed?"},
                "output": "Found 3 supporting chunks.",
                "success": True,
                "duration_ms": 82.4,
            }
        }
    )

    tool_name: str
    input: dict
    output: str
    success: bool
    duration_ms: float


class AgentStep(BaseModel):
    """One iteration of the agent loop."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "iteration": 2,
                "thought": "I should verify with graph context.",
                "tool_name": "graph_query",
                "tool_input": {"query": "How is service A connected to database B?"},
                "tool_result": "Found direct dependency path.",
                "was_final": False,
            }
        }
    )

    iteration: int
    thought: str | None = None
    tool_name: str | None = None
    tool_input: dict | None = None
    tool_result: str | None = None
    was_final: bool = False


class AgentResponse(BaseModel):
    """Outbound response from the agent endpoint."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "answer": "The migration risk is highest around failover sequencing.",
                "steps": [
                    {
                        "iteration": 1,
                        "thought": "Need document evidence.",
                        "tool_name": "rag_search",
                        "tool_input": {"query": "failover sequencing risk"},
                        "tool_result": "Two chunks mention cutover windows.",
                        "was_final": False,
                    }
                ],
                "tool_calls_made": 1,
                "iterations": 2,
                "session_id": "session-123",
            }
        }
    )

    answer: str
    steps: list[AgentStep] = Field(default_factory=list)
    tool_calls_made: int = 0
    iterations: int = 0
    session_id: str | None = None


class SessionMessage(BaseModel):
    """A single persisted conversation message."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"role": "user", "content": "Summarize the document."}}
    )

    role: str
    content: str
    created_at: datetime = Field(default_factory=now_utc)


class SessionCreateRequest(BaseModel):
    """Create-session request for chat session CRUD endpoints."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"session_id": "session-123"}}
    )

    session_id: str | None = None


class SessionSummary(BaseModel):
    """Session metadata summary returned by list/get endpoints."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "session-123",
                "created_at": "2026-04-05T09:00:00Z",
                "updated_at": "2026-04-05T09:05:00Z",
                "message_count": 6,
                "approx_tokens": 412,
            }
        }
    )

    session_id: str
    created_at: datetime
    updated_at: datetime
    message_count: int
    approx_tokens: int


class SessionDetail(SessionSummary):
    """Detailed session payload including message history."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "session-123",
                "created_at": "2026-04-05T09:00:00Z",
                "updated_at": "2026-04-05T09:05:00Z",
                "message_count": 2,
                "approx_tokens": 120,
                "messages": [
                    {"role": "user", "content": "Summarize failover notes.", "created_at": "2026-04-05T09:00:00Z"},
                    {"role": "assistant", "content": "Key risk is cutover timing.", "created_at": "2026-04-05T09:00:02Z"},
                ],
            }
        }
    )

    messages: list[SessionMessage] = Field(default_factory=list)


class SessionListResponse(BaseModel):
    """Paginated-like response for listing sessions."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "total": 1,
                "sessions": [
                    {
                        "session_id": "session-123",
                        "created_at": "2026-04-05T09:00:00Z",
                        "updated_at": "2026-04-05T09:05:00Z",
                        "message_count": 6,
                        "approx_tokens": 412,
                    }
                ],
            }
        }
    )

    total: int
    sessions: list[SessionSummary]


class SessionDeleteResponse(BaseModel):
    """Delete-session response payload."""

    model_config = ConfigDict(
        json_schema_extra={"example": {"session_id": "session-123", "deleted": True}}
    )

    session_id: str
    deleted: bool


class ChatStreamEventType(str, Enum):
    """SSE event names emitted by the streaming chat endpoint."""

    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    DELTA = "delta"
    FINAL_ANSWER = "final_answer"
    ERROR = "error"
    DONE = "done"


class ChatStreamEvent(BaseModel):
    """Structured payload encoded into SSE frames."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "event_id": "d3f214df-7750-436f-a521-f3eab8f5617a",
                "event_type": "delta",
                "session_id": "session-123",
                "iteration": 1,
                "data": {"delta": "The document suggests..."},
                "created_at": "2026-04-05T09:00:02Z",
            }
        }
    )

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    event_type: ChatStreamEventType
    session_id: str | None = None
    iteration: int | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=now_utc)
