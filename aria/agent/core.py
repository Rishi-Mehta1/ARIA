"""ARIA agent — agentic tool-use loop over LLM + internal + MCP tools."""

from __future__ import annotations

import json
import time
from typing import Any

from core.llm import LLMClient
from core.logger import get_logger
from tools.registry import ToolRegistry, get_registry

from agent.executor import InternalToolExecutor
from agent.models import AgentRequest, AgentResponse, AgentStep
from agent.system_prompt import build_system_prompt
from agent.tool_definitions import ALL_INTERNAL_TOOLS, INTERNAL_TOOL_NAMES

logger = get_logger(__name__)


class ARIAAgent:
    """Stateless agent that runs one request through the tool-use loop."""

    def __init__(self, llm: LLMClient, tool_registry: ToolRegistry) -> None:
        self.llm = llm
        self.tool_registry = tool_registry
        self.internal_executor = InternalToolExecutor()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self, request: AgentRequest) -> AgentResponse:
        """Execute the agentic loop for a single user query and return the response."""
        # 1. Build the combined tool list
        all_tools = self._build_tool_list(request.tools_override)
        tool_names = [t["function"]["name"] for t in all_tools]

        # 2. Build the system prompt
        system_prompt = build_system_prompt(tool_names)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": request.query},
        ]

        steps: list[AgentStep] = []
        tool_calls_made = 0

        for iteration in range(1, request.max_iterations + 1):
            # 3. Call the LLM
            logger.info(
                "Agent iteration start",
                extra={
                    "iteration": iteration,
                    "session_id": request.session_id,
                    "message_count": len(messages),
                },
            )

            assistant_dict = self.llm.chat(
                messages=messages,
                tools=all_tools,
            )

            # 4. Extract reasoning (thought) if present
            thought = self._extract_thought(assistant_dict)

            # 5. Check for tool_calls
            tool_calls = assistant_dict.get("tool_calls")
            if not tool_calls:
                # No tool calls → final answer
                answer = assistant_dict.get("content") or ""
                steps.append(AgentStep(
                    iteration=iteration,
                    thought=thought,
                    was_final=True,
                ))
                return AgentResponse(
                    answer=answer,
                    steps=steps,
                    tool_calls_made=tool_calls_made,
                    iterations=iteration,
                    session_id=request.session_id,
                )

            # 6. Append assistant message (with tool_calls) to history
            history_msg = self._build_assistant_history_msg(assistant_dict)
            messages.append(history_msg)

            # 7. Execute each tool call and append results
            for tc in tool_calls:
                fn = tc.get("function", {})
                tc_id = tc.get("id", "")
                tc_name = fn.get("name", "")
                tc_args = self._parse_arguments(fn.get("arguments", "{}"))

                logger.info(
                    "Agent tool call",
                    extra={
                        "iteration": iteration,
                        "tool_name": tc_name,
                        "session_id": request.session_id,
                    },
                )

                start = time.perf_counter()
                tool_result = await self._execute_tool(tc_name, tc_args)
                duration_ms = (time.perf_counter() - start) * 1000

                result_text = self._tool_result_to_string(tool_result)
                tool_calls_made += 1

                # Append tool-role message for the LLM
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": result_text,
                })

                steps.append(AgentStep(
                    iteration=iteration,
                    thought=thought,
                    tool_name=tc_name,
                    tool_input=tc_args,
                    tool_result=result_text[:2000],  # trim for response payload
                    was_final=False,
                ))

                # Only include thought on the first tool call of this iteration
                thought = None

        # 8. Max-iterations guard — ask LLM for a final summary
        logger.warning(
            "Agent hit max iterations",
            extra={"max_iterations": request.max_iterations, "session_id": request.session_id},
        )
        messages.append({
            "role": "user",
            "content": (
                "You have reached the maximum number of tool-call iterations. "
                "Please provide the best answer you can with the information gathered so far."
            ),
        })
        final_dict = self.llm.chat(messages=messages)
        answer = final_dict.get("content") or ""
        answer = f"{answer}\n\n[Max iterations reached. Answer may be incomplete.]"
        steps.append(AgentStep(
            iteration=request.max_iterations,
            thought=self._extract_thought(final_dict),
            was_final=True,
        ))
        return AgentResponse(
            answer=answer,
            steps=steps,
            tool_calls_made=tool_calls_made,
            iterations=request.max_iterations,
            session_id=request.session_id,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_tool_list(self, tools_override: list[str] | None) -> list[dict]:
        """Combine internal tool definitions with MCP tools from the registry."""
        mcp_tools = self.tool_registry.to_openai_tools()
        combined = list(ALL_INTERNAL_TOOLS) + mcp_tools

        if tools_override is not None:
            allowed = set(tools_override)
            combined = [t for t in combined if t["function"]["name"] in allowed]

        return combined

    async def _execute_tool(self, tool_name: str, tool_input: dict) -> Any:
        """Route to internal executor or MCP registry."""
        if tool_name in INTERNAL_TOOL_NAMES:
            return await self.internal_executor.execute(tool_name, tool_input)
        return await self.tool_registry.execute(tool_name, **tool_input)

    @staticmethod
    def _extract_thought(assistant_dict: dict) -> str | None:
        """Pull reasoning_details from the LLM response if available."""
        raw = assistant_dict.get("reasoning_details")
        if raw is None:
            return None
        if isinstance(raw, str):
            return raw
        return json.dumps(raw, ensure_ascii=False)

    @staticmethod
    def _build_assistant_history_msg(assistant_dict: dict) -> dict[str, Any]:
        """Build the assistant message for conversation history, preserving reasoning_details."""
        msg: dict[str, Any] = {
            "role": "assistant",
            "content": assistant_dict.get("content") or "",
        }
        if assistant_dict.get("tool_calls"):
            msg["tool_calls"] = assistant_dict["tool_calls"]
        # Preserve reasoning_details so OpenRouter can maintain chain-of-thought
        if assistant_dict.get("reasoning_details") is not None:
            msg["reasoning_details"] = assistant_dict["reasoning_details"]
        return msg

    @staticmethod
    def _parse_arguments(raw: str | dict) -> dict:
        """Parse tool call arguments — handle both string JSON and already-parsed dicts."""
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return {}

    @staticmethod
    def _tool_result_to_string(result: Any) -> str:
        """Convert any tool result to a plain-text string for the LLM."""
        if isinstance(result, str):
            return result
        if hasattr(result, "error") and result.error:
            return f"[Tool error] {result.error}"
        if hasattr(result, "result"):
            inner = result.result
            if inner is None:
                return "No results returned."
            if isinstance(inner, str):
                return inner
            if isinstance(inner, dict):
                return json.dumps(inner, indent=2, default=str)
            if isinstance(inner, list):
                return json.dumps(inner, indent=2, default=str)
            return str(inner)
        if isinstance(result, dict):
            return json.dumps(result, indent=2, default=str)
        return str(result)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_agent: ARIAAgent | None = None


def get_agent() -> ARIAAgent:
    """Return the shared ARIAAgent singleton (created on first call)."""
    global _agent
    if _agent is None:
        _agent = ARIAAgent(
            llm=LLMClient(),
            tool_registry=get_registry(),
        )
    return _agent
