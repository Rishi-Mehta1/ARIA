"""
+==============================================================+
|           ARIA MCP TOOL TEMPLATE -- COPY & CUSTOMIZE        |
+==============================================================+

HOW TO ADD A NEW TOOL IN UNDER 10 MINUTES:

  Step 1: Copy this file -> tools/your_tool_name.py
  Step 2: Rename MyCustomTool -> YourToolName
  Step 3: Fill in name, description, parameters, execute()
  Step 4: Add any required API keys to core/config.py + .env.example
  Step 5: Register in main.py lifespan:
              from tools.your_tool_name import YourToolName
              registry.register(YourToolName())
  Step 6: Tool appears instantly in GET /chat/tools and agent tool list

RULES TO FOLLOW:
  - name:        unique snake_case string e.g. "my_tool"
  - description: tell the LLM WHEN to use it and WHEN NOT TO
  - execute():   NEVER raise -- always return ToolResult
  - Credentials: check at execute() time, not __init__
  - Tests:       create tests/test_your_tool.py, mock all HTTP
"""

from __future__ import annotations

import time

import httpx
from pydantic import BaseModel

from core.config import get_settings
from core.logger import get_logger
from tools.base import BaseTool, ToolParameter, ToolResult
from tools.exceptions import ToolExecutionError

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Step 1 — Optional: define structured response models
# ---------------------------------------------------------------------------

class MyToolResponse(BaseModel):
    field_one: str
    field_two: int
    # Add fields matching what your API returns


# ---------------------------------------------------------------------------
# Step 2 — The tool class
# ---------------------------------------------------------------------------

class MyCustomTool(BaseTool):

    # -- 2a. Identity --------------------------------------------------------

    @property
    def name(self) -> str:
        return "my_custom_tool"   # snake_case, unique across all tools

    @property
    def description(self) -> str:
        return (
            "One paragraph description the LLM reads to decide whether to call this tool. "
            "Be specific: what does it do, what does it return, WHEN to use it, "
            "and importantly WHEN NOT TO USE IT "
            "(e.g. 'Do not use for X, use Y instead')."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="required_param",
                type="string",       # string | integer | boolean | array | object
                description="Describe what this parameter does and give an example value.",
                required=True,
            ),
            ToolParameter(
                name="optional_param",
                type="integer",
                description="An optional parameter with a default.",
                required=False,
                default=10,
            ),
            ToolParameter(
                name="enum_param",
                type="string",
                description="Only accepts specific values.",
                required=False,
                default="option_a",
                enum=["option_a", "option_b", "option_c"],
            ),
        ]

    # -- 2b. Credential check helper -----------------------------------------

    def _is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.MY_API_KEY)   # replace with your actual key field

    # -- 2c. Core API call ---------------------------------------------------

    async def _call_api(self, param: str) -> dict:
        """
        Make the actual HTTP call here.
        Use httpx.AsyncClient with a timeout.
        Raise ToolExecutionError on non-2xx responses.
        """
        settings = get_settings()
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                "https://api.yourservice.com/endpoint",
                headers={"Authorization": f"Bearer {settings.MY_API_KEY}"},
                params={"query": param},
            )
        if response.status_code != 200:
            raise ToolExecutionError(
                self.name,
                f"API returned {response.status_code}: {response.text[:200]}",
            )
        return response.json()

    # -- 2d. execute() — the only public method the registry calls -----------

    async def execute(self, **kwargs) -> ToolResult:
        t0 = time.monotonic()
        try:
            # Step 1: Check credentials
            if not self._is_configured():
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    result=None,
                    error=(
                        "MY_API_KEY not configured. "
                        "Add it to .env to enable this tool."
                    ),
                    execution_ms=0,
                )

            # Step 2: Extract inputs (safe_execute fills defaults already)
            required_param: str = kwargs["required_param"]
            optional_param: int = int(kwargs.get("optional_param", 10))

            # Step 3: Call API
            raw = await self._call_api(required_param)

            # Step 4: Map response to your model
            response = MyToolResponse(
                field_one=raw.get("field_one", ""),
                field_two=raw.get("field_two", 0),
            )

            # Step 5: Return success ToolResult
            return ToolResult(
                tool_name=self.name,
                success=True,
                result=response.model_dump(),
                execution_ms=int((time.monotonic() - t0) * 1000),
                metadata={"param": required_param},   # add useful debug info
            )

        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=int((time.monotonic() - t0) * 1000),
            )
