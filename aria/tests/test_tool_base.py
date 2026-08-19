"""Unit tests for tools/base.py — ToolSchema, BaseTool, validate_inputs, safe_execute."""

from __future__ import annotations

import pytest

from tools.base import BaseTool, ToolParameter, ToolResult, ToolSchema
from tools.example_tool import EchoTool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _BrokenTool(BaseTool):
    """Tool whose execute() always raises — used to test safe_execute error handling."""

    @property
    def name(self) -> str:
        return "broken"

    @property
    def description(self) -> str:
        return "Always raises."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [ToolParameter(name="x", type="string", description="ignored")]

    async def execute(self, **kwargs) -> ToolResult:
        raise RuntimeError("deliberate failure")


class _EnumTool(BaseTool):
    """Tool with an enum-constrained parameter — used to test enum validation."""

    @property
    def name(self) -> str:
        return "enum_tool"

    @property
    def description(self) -> str:
        return "Enum test tool."

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="color",
                type="string",
                description="Allowed colors",
                required=True,
                enum=["red", "green", "blue"],
            )
        ]

    async def execute(self, **kwargs) -> ToolResult:
        return ToolResult(
            tool_name=self.name, success=True, result=kwargs["color"], execution_ms=0
        )


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------

def test_echo_tool_schema():
    tool = EchoTool()
    schema = tool.get_schema()
    assert schema.name == "echo"
    assert len(schema.parameters) == 2


def test_to_openai_tool_format():
    tool = EchoTool()
    openai_def = tool.get_schema().to_openai_tool()

    assert openai_def["type"] == "function"
    func = openai_def["function"]
    assert func["name"] == "echo"
    assert "description" in func

    params = func["parameters"]
    assert params["type"] == "object"
    assert "message" in params["properties"]
    assert "repeat" in params["properties"]
    assert "message" in params["required"]
    # 'repeat' is optional — must NOT be in required list
    assert "repeat" not in params["required"]


# ---------------------------------------------------------------------------
# execute() tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_echo_tool_execute():
    tool = EchoTool()
    result = await tool.execute(message="hello")
    assert result.success is True
    assert result.result["echo"] == "hello"


@pytest.mark.asyncio
async def test_echo_tool_repeat():
    tool = EchoTool()
    result = await tool.execute(message="hi", repeat=3)
    assert result.result["echo"] == "hihihi"


# ---------------------------------------------------------------------------
# validate_inputs() tests
# ---------------------------------------------------------------------------

def test_validate_inputs_missing_required():
    tool = EchoTool()
    valid, msg = tool.validate_inputs({})
    assert valid is False
    assert msg is not None
    assert "message" in msg


def test_validate_inputs_wrong_type():
    tool = EchoTool()
    # 'repeat' must be integer; pass a string
    valid, msg = tool.validate_inputs({"message": "hello", "repeat": "not_an_int"})
    assert valid is False
    assert msg is not None
    assert "repeat" in msg


def test_validate_inputs_enum_constraint():
    tool = _EnumTool()
    valid, msg = tool.validate_inputs({"color": "purple"})
    assert valid is False
    assert msg is not None
    assert "purple" in msg or "color" in msg


def test_validate_inputs_enum_valid():
    tool = _EnumTool()
    valid, msg = tool.validate_inputs({"color": "red"})
    assert valid is True
    assert msg is None


def test_validate_inputs_all_valid():
    tool = EchoTool()
    valid, msg = tool.validate_inputs({"message": "hello", "repeat": 2})
    assert valid is True
    assert msg is None


# ---------------------------------------------------------------------------
# safe_execute() tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_safe_execute_catches_exception():
    tool = _BrokenTool()
    result = await tool.safe_execute(x="anything")
    assert result.success is False
    assert result.error is not None
    assert "deliberate failure" in result.error


@pytest.mark.asyncio
async def test_safe_execute_validation_failure_returns_tool_result():
    tool = EchoTool()
    # Missing required 'message' param
    result = await tool.safe_execute()
    assert result.success is False
    assert result.error is not None


@pytest.mark.asyncio
async def test_safe_execute_happy_path():
    tool = EchoTool()
    result = await tool.safe_execute(message="world")
    assert result.success is True
    assert result.result["echo"] == "world"
    assert result.tool_name == "echo"


@pytest.mark.asyncio
async def test_safe_execute_fills_default():
    """safe_execute should inject default=1 for 'repeat' when omitted."""
    tool = EchoTool()
    result = await tool.safe_execute(message="x")
    assert result.success is True
    assert result.result["echo"] == "x"  # message * 1
