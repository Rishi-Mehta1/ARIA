"""Domain exceptions for the ARIA MCP tool layer."""


class ToolNotFoundError(Exception):
    def __init__(self, tool_name: str) -> None:
        super().__init__(f"Tool '{tool_name}' is not registered in the registry")
        self.tool_name = tool_name


class ToolValidationError(Exception):
    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"Validation failed for tool '{tool_name}': {reason}")
        self.tool_name = tool_name
        self.reason = reason


class ToolExecutionError(Exception):
    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"Execution failed for tool '{tool_name}': {reason}")
        self.tool_name = tool_name
        self.reason = reason
