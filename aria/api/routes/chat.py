"""Chat endpoints — tool inspection, manual tool execution, and agent orchestration."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agent.core import get_agent
from agent.models import AgentRequest, AgentResponse
from agent.tool_definitions import INTERNAL_TOOL_NAMES, get_internal_tool_descriptions
from tools.base import ToolResult, ToolSchema
from tools.registry import get_registry

router = APIRouter(prefix="/chat", tags=["Chat"])


class ToolExecuteRequest(BaseModel):
    tool_name: str
    inputs: dict = {}


@router.get("/")
async def chat_root() -> dict[str, str]:
    return {"message": "chat router live"}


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
