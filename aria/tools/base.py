"""Abstract base class and shared models for all ARIA MCP tools."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from core.logger import get_logger

logger = get_logger(__name__)


class ToolParameter(BaseModel):
    name: str
    type: str  # "string" | "integer" | "boolean" | "array" | "object"
    description: str
    required: bool = True
    default: Any = None
    enum: list[Any] | None = None  # allowed values if constrained


class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: list[ToolParameter]

    def to_openai_tool(self) -> dict:
        """Convert to OpenAI/Anthropic-compatible tool definition format."""
        properties: dict[str, dict] = {}
        required_params: list[str] = []

        for param in self.parameters:
            prop: dict[str, Any] = {
                "type": param.type,
                "description": param.description,
            }
            if param.enum is not None:
                prop["enum"] = param.enum
            if param.default is not None:
                prop["default"] = param.default
            properties[param.name] = prop
            if param.required:
                required_params.append(param.name)

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required_params,
                },
            },
        }


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    result: Any  # structured output — type depends on tool
    error: str | None = None
    execution_ms: int
    metadata: dict = {}  # tool-specific extras (source URL, model used, etc.)


# ---------------------------------------------------------------------------
# Type coercion helpers
# ---------------------------------------------------------------------------

_TYPE_MAP: dict[str, type] = {
    "string": str,
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _coerce(value: Any, type_name: str) -> Any:
    """Attempt to coerce *value* to the Python type matching *type_name*."""
    target = _TYPE_MAP.get(type_name)
    if target is None:
        return value  # unknown type — pass through
    if isinstance(value, target):
        return value
    # Allow lenient int→bool coercion only when the param type IS boolean
    if target is bool:
        return bool(value)
    if target is int:
        return int(value)  # raises ValueError on bad input — caught by caller
    return value


class BaseTool(ABC):
    """
    Abstract base class for all ARIA MCP tools.
    Every tool must implement name, description, parameters, and execute().
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique snake_case identifier: 'web_search', 'gmail_search', etc."""

    @property
    @abstractmethod
    def description(self) -> str:
        """
        One-paragraph description the LLM reads to decide whether to call this tool.
        Be specific about what it does, what it returns, and when NOT to use it.
        """

    @property
    @abstractmethod
    def parameters(self) -> list[ToolParameter]:
        """List of input parameters this tool accepts."""

    @abstractmethod
    async def execute(self, **kwargs) -> ToolResult:
        """
        Execute the tool with validated kwargs.
        Must return ToolResult — never raise exceptions, always catch and
        return ToolResult(success=False, error=str(e)) on failure.
        """

    # ------------------------------------------------------------------
    # Concrete helpers
    # ------------------------------------------------------------------

    def get_schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
        )

    def validate_inputs(self, kwargs: dict) -> tuple[bool, str | None]:
        """
        Validate inputs against parameter schema before execute() is called.
        Returns (True, None) if valid, (False, error_message) if not.
        Checks: required params present, types match, enum constraints respected.
        """
        param_map = {p.name: p for p in self.parameters}

        # 1. Required params present
        for param in self.parameters:
            if param.required and param.name not in kwargs:
                return False, f"Missing required parameter: '{param.name}'"

        # 2. Type and enum checks for every provided value
        for key, value in kwargs.items():
            param = param_map.get(key)
            if param is None:
                # Unknown params are tolerated (tools can ignore extras)
                continue

            # Type check
            expected = _TYPE_MAP.get(param.type)
            if expected is not None and not isinstance(value, expected):
                # Allow int where boolean is expected (common JSON ambiguity)
                if not (param.type == "boolean" and isinstance(value, int)):
                    return (
                        False,
                        f"Parameter '{key}' expected type '{param.type}', "
                        f"got '{type(value).__name__}'",
                    )

            # Enum check
            if param.enum is not None and value not in param.enum:
                return (
                    False,
                    f"Parameter '{key}' value {value!r} not in allowed values: "
                    f"{param.enum}",
                )

        return True, None

    async def safe_execute(self, **kwargs) -> ToolResult:
        """
        Public entry point called by the registry.
        1. validate_inputs(kwargs) → return error ToolResult if invalid
        2. execute(**kwargs) → return result
        3. Catch any unhandled exception → return ToolResult(success=False)
        4. Log: tool_name, success, execution_ms
        """
        start = time.monotonic()

        # Fill in defaults for missing optional params before validation
        for param in self.parameters:
            if not param.required and param.name not in kwargs and param.default is not None:
                kwargs[param.name] = param.default

        valid, error_msg = self.validate_inputs(kwargs)
        if not valid:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.warning(
                "Tool validation failed",
                extra={"tool_name": self.name, "error": error_msg},
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=error_msg,
                execution_ms=elapsed,
            )

        try:
            result = await self.execute(**kwargs)
        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.monotonic() - start) * 1000)
            logger.error(
                "Tool execution raised unhandled exception",
                extra={"tool_name": self.name, "error": str(exc)},
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=elapsed,
            )

        elapsed = int((time.monotonic() - start) * 1000)
        # Patch execution_ms to include safe_execute overhead
        result = result.model_copy(update={"execution_ms": elapsed})
        logger.info(
            "Tool executed",
            extra={
                "tool_name": self.name,
                "success": result.success,
                "execution_ms": elapsed,
            },
        )
        return result
