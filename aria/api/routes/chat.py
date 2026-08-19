"""Chat endpoints — tool inspection, manual tool execution, and agent orchestration."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from agent.core import get_agent
from agent.models import (
    AgentRequest,
    AgentResponse,
    ChatRequest,
    ChatStreamEvent,
    ChatStreamEventType,
    SessionCreateRequest,
    SessionDeleteResponse,
    SessionDetail,
    SessionListResponse,
)
from agent.session_store import get_session_store
from agent.tool_definitions import get_internal_tool_descriptions
from tools.base import ToolResult, ToolSchema
from tools.registry import get_registry

router = APIRouter(prefix="/chat", tags=["Chat"])


class ToolExecuteRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "tool_name": "web_search",
                "inputs": {"query": "latest FastAPI release notes", "top_k": 3},
            }
        }
    )

    tool_name: str
    inputs: dict = Field(default_factory=dict)


@router.get("/")
async def chat_root() -> dict[str, str]:
    return {"message": "chat router live"}


def _format_sse(event_name: str, payload: dict) -> str:
    """Encode one SSE frame with named event and JSON payload."""
    encoded = json.dumps(payload, default=str, ensure_ascii=False)
    return f"event: {event_name}\ndata: {encoded}\n\n"


@router.post("/")
async def chat_stream(request: ChatRequest) -> StreamingResponse:
    """Master streaming chat endpoint with tool events and token deltas over SSE."""
    store = get_session_store()
    if request.session_id:
        session_id = request.session_id
        store.create_session(session_id)
    else:
        session_id = store.create_session().session_id

    resolved_request = request.model_copy(update={"session_id": session_id})
    agent = get_agent()

    async def _stream() -> AsyncIterator[str]:
        try:
            async for event in agent.run_streaming(resolved_request):
                payload = event.model_dump(mode="json")
                yield _format_sse(event.event_type.value, payload)
        except Exception as exc:  # noqa: BLE001
            error_event = ChatStreamEvent(
                event_type=ChatStreamEventType.ERROR,
                session_id=session_id,
                data={"error": str(exc)},
            )
            yield _format_sse(error_event.event_type.value, error_event.model_dump(mode="json"))
            done_event = ChatStreamEvent(
                event_type=ChatStreamEventType.DONE,
                session_id=session_id,
                data={"error": True},
            )
            yield _format_sse(done_event.event_type.value, done_event.model_dump(mode="json"))

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions", response_model=SessionDetail)
async def create_session(request: SessionCreateRequest | None = None) -> SessionDetail:
    """Create a chat session for multi-turn conversation memory."""
    payload = request or SessionCreateRequest()
    return get_session_store().create_session(payload.session_id)


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(limit: int = Query(default=50, ge=1, le=200)) -> SessionListResponse:
    """List active chat sessions ordered by most recently updated."""
    sessions = get_session_store().list_sessions(limit=limit)
    return SessionListResponse(total=len(sessions), sessions=sessions)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(session_id: str) -> SessionDetail:
    """Fetch one session with full message history."""
    session = get_session_store().get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.delete("/sessions/{session_id}", response_model=SessionDeleteResponse)
async def delete_session(session_id: str) -> SessionDeleteResponse:
    """Delete one chat session and all associated history."""
    deleted = get_session_store().delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return SessionDeleteResponse(session_id=session_id, deleted=True)


@router.get("/tools", response_model=list[ToolSchema])
async def list_tools() -> list[ToolSchema]:
    """Return schemas for all registered tools. Used for agent inspection and debugging."""
    return get_registry().list_tools()


@router.post("/tools/execute", response_model=ToolResult)
async def execute_tool(request: ToolExecuteRequest) -> ToolResult:
    """
    Manually execute any registered tool by name.
    Lets you test any tool via Swagger before wiring the Phase 6 agent.
    Returns a ToolResult regardless of success — never raises HTTP 500 on tool failure.
    """
    registry = get_registry()
    if not registry.is_registered(request.tool_name):
        raise HTTPException(
            status_code=404,
            detail=f"Tool '{request.tool_name}' is not registered.",
        )
    return await registry.execute(request.tool_name, **request.inputs)


# ---------------------------------------------------------------------------
# Agent endpoints
# ---------------------------------------------------------------------------


@router.get("/agent/tools")
async def agent_tools() -> list[dict]:
    """List all tools the agent can use — internal (RAG/graph/fusion) + MCP registry tools."""
    internal = get_internal_tool_descriptions()
    mcp = [
        {"name": schema.name, "description": schema.description}
        for schema in get_registry().list_tools()
    ]
    return internal + mcp


@router.post("/agent", response_model=AgentResponse)
async def agent_endpoint(request: AgentRequest) -> AgentResponse:
    """Run the ARIA agent: tool-use loop that orchestrates RAG, graph, and MCP tools."""
    agent = get_agent()
    return await agent.run(request)
