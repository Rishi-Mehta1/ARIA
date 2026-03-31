"""Pydantic models for the ARIA agent orchestration loop."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AgentRequest(BaseModel):
    """Inbound request to the agent endpoint."""

    model_config = ConfigDict(frozen=False)

    query: str = Field(min_length=1, description="The user's natural-language question")
    session_id: str | None = Field(default=None, description="Reserved for Phase 6.2 memory")
    max_iterations: int = Field(default=10, ge=1, le=30, description="Hard cap on tool-use loop iterations")
    tools_override: list[str] | None = Field(
        default=None,
        description="If set, restrict the agent to only these tool names",
    )


class ToolCallRecord(BaseModel):
    """Flat record of a single tool invocation for audit / debugging."""

    tool_name: str
    input: dict
    output: str
    success: bool
    duration_ms: float


class AgentStep(BaseModel):
    """One iteration of the agent loop."""

    iteration: int
    thought: str | None = None
    tool_name: str | None = None
    tool_input: dict | None = None
    tool_result: str | None = None
    was_final: bool = False


class AgentResponse(BaseModel):
    """Outbound response from the agent endpoint."""

    answer: str
    steps: list[AgentStep] = Field(default_factory=list)
    tool_calls_made: int = 0
    iterations: int = 0
    session_id: str | None = None
