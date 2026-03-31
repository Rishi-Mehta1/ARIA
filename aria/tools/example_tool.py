"""EchoTool — dummy tool for testing the base class and registry end-to-end."""

from __future__ import annotations

from tools.base import BaseTool, ToolParameter, ToolResult


class EchoTool(BaseTool):
    """
    Returns whatever input it receives.
    Used exclusively for testing the tool base class and registry.
    No external API calls. Safe to run without any credentials.
    """

    @property
    def name(self) -> str:
        return "echo"

    @property
    def description(self) -> str:
        return (
            "Echoes back the input message. "
            "Use only for testing the tool framework — not for production queries."
        )

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(
                name="message",
                type="string",
                description="The message to echo back",
                required=True,
            ),
            ToolParameter(
                name="repeat",
                type="integer",
                description="How many times to repeat the message",
                required=False,
                default=1,
            ),
        ]

    async def execute(self, **kwargs) -> ToolResult:
        message: str = kwargs["message"]
        repeat: int = kwargs.get("repeat", 1)
        return ToolResult(
            tool_name=self.name,
            success=True,
            result={"echo": message * repeat},
            execution_ms=0,
        )
