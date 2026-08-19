"""Unit tests for tools/registry.py — ToolRegistry and get_registry() singleton."""

from __future__ import annotations

import pytest

from tools.base import BaseTool, ToolParameter, ToolResult
from tools.example_tool import EchoTool
from tools.registry import ToolRegistry, get_registry


# ---------------------------------------------------------------------------
# Helpers — lightweight extra tools used by multi-tool tests
# ---------------------------------------------------------------------------

class _PingTool(BaseTool):
    @property
    def name(self) -> str:
        return "ping"

    @property
    def description(self) -> str:
        return "Returns pong."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult(tool_name=self.name, success=True, result="pong", execution_ms=0)


class _FooTool(BaseTool):
    @property
    def name(self) -> str:
        return "foo"

    @property
    def description(self) -> str:
        return "Foo tool."

    @property
    def parameters(self) -> list[ToolParameter]:
        return []

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult(tool_name=self.name, success=True, result="bar", execution_ms=0)


# ---------------------------------------------------------------------------
# Fixture — fresh registry per test (avoids singleton bleed-through)
# ---------------------------------------------------------------------------

@pytest.fixture
def registry() -> ToolRegistry:
    """Return a fresh ToolRegistry instance (not the singleton)."""
    return ToolRegistry()


# ---------------------------------------------------------------------------
# Registration tests
# ---------------------------------------------------------------------------

def test_register_tool(registry):
    registry.register(EchoTool())
    assert registry.is_registered("echo") is True


def test_register_duplicate_raises(registry):
    registry.register(EchoTool())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(EchoTool())


def test_unregister_tool(registry):
    registry.register(EchoTool())
    registry.unregister("echo")
    assert registry.is_registered("echo") is False


def test_unregister_nonexistent_is_noop(registry):
    """unregister() on an unknown name must not raise."""
    registry.unregister("does_not_exist")  # should not raise


# ---------------------------------------------------------------------------
# Lookup tests
# ---------------------------------------------------------------------------

def test_get_tool_returns_correct_instance(registry):
    tool = EchoTool()
    registry.register(tool)
    assert isinstance(registry.get("echo"), EchoTool)


def test_get_unknown_tool_returns_none(registry):
    assert registry.get("nonexistent") is None


def test_is_registered_false_for_unknown(registry):
    assert registry.is_registered("ghost") is False


# ---------------------------------------------------------------------------
# Schema / discovery tests
# ---------------------------------------------------------------------------

def test_list_tools_returns_schemas(registry):
    registry.register(EchoTool())
    registry.register(_PingTool())
    schemas = registry.list_tools()
    assert len(schemas) == 2
    names = {s.name for s in schemas}
    assert "echo" in names
    assert "ping" in names


def test_to_openai_tools_format(registry):
    registry.register(EchoTool())
    registry.register(_PingTool())
    openai_tools = registry.to_openai_tools()
    assert len(openai_tools) == 2
    for entry in openai_tools:
        assert entry["type"] == "function"
        assert "name" in entry["function"]


# ---------------------------------------------------------------------------
# Execution tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_execute_via_registry(registry):
    registry.register(EchoTool())
    result = await registry.execute("echo", message="hi")
    assert result.success is True
    assert result.result["echo"] == "hi"


@pytest.mark.asyncio
async def test_execute_unknown_tool_returns_error_result(registry):
    """Must return ToolResult(success=False), not raise an exception."""
    result = await registry.execute("no_such_tool")
    assert result.success is False
    assert result.error is not None
    assert "not registered" in result.error


# ---------------------------------------------------------------------------
# Singleton tests
# ---------------------------------------------------------------------------

def test_singleton_same_instance():
    a = get_registry()
    b = get_registry()
    assert a is b


# ---------------------------------------------------------------------------
# tool_count property
# ---------------------------------------------------------------------------

def test_tool_count_property(registry):
    assert registry.tool_count == 0
    registry.register(EchoTool())
    registry.register(_PingTool())
    registry.register(_FooTool())
    assert registry.tool_count == 3
