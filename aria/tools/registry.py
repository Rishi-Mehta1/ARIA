"""Central MCP tool registry — single source of truth for tool discovery and dispatch."""

from __future__ import annotations

from functools import lru_cache

from core.logger import get_logger
from tools.base import BaseTool, ToolResult, ToolSchema

logger = get_logger(__name__)


class ToolRegistry:
    """Central registry that the Phase 6 orchestration agent calls into."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, tool: BaseTool) -> None:
        """
        Register a tool instance.
        Raises ValueError if a tool with the same name is already registered.
        """
        if tool.name in self._tools:
            raise ValueError(
                f"Tool '{tool.name}' is already registered. "
                "Unregister it first or use a unique name."
            )
        self._tools[tool.name] = tool
        logger.info(
            "Tool registered",
            extra={
                "tool_name": tool.name,
                "description_preview": tool.description[:60],
                "param_count": len(tool.parameters),
            },
        )

    def unregister(self, tool_name: str) -> None:
        """Remove a tool by name. Silent no-op if not found."""
        if tool_name in self._tools:
            del self._tools[tool_name]
            logger.info("Tool unregistered", extra={"tool_name": tool_name})

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, tool_name: str) -> BaseTool | None:
        """Return tool by name or None if not registered."""
        return self._tools.get(tool_name)

    def is_registered(self, tool_name: str) -> bool:
        """Check if a tool is registered."""
        return tool_name in self._tools

    @property
    def tool_count(self) -> int:
        """Number of registered tools."""
        return len(self._tools)

    # ------------------------------------------------------------------
    # Schema / discovery
    # ------------------------------------------------------------------

    def list_tools(self) -> list[ToolSchema]:
        """Return schemas for all registered tools — used by agent to build tool list."""
        return [tool.get_schema() for tool in self._tools.values()]

    def to_openai_tools(self) -> list[dict]:
        """Return all tools in OpenAI-compatible format for LLM tool-use calls."""
        return [tool.get_schema().to_openai_tool() for tool in self._tools.values()]

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    async def execute(self, tool_name: str, **kwargs) -> ToolResult:
        """
        Execute a tool by name via safe_execute().
        Returns ToolResult(success=False, error="Tool not found") if unregistered.
        This is the ONLY method the Phase 6 agent calls — never calls tools directly.
        """
        tool = self._tools.get(tool_name)
        if tool is None:
            logger.warning("Execute called for unknown tool", extra={"tool_name": tool_name})
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"Tool '{tool_name}' is not registered in the registry",
                execution_ms=0,
            )
        return await tool.safe_execute(**kwargs)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_registry() -> ToolRegistry:
    """Return the shared ToolRegistry instance (created once per process)."""
    return ToolRegistry()
