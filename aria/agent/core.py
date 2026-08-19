"""ARIA agent — agentic tool-use loop over LLM + internal + MCP tools."""

from __future__ import annotations

from collections.abc import AsyncIterator
import json
import time
from typing import Any

from core.llm import LLMClient
from core.logger import get_logger
from tools.registry import ToolRegistry, get_registry

from agent.executor import InternalToolExecutor
from agent.models import (
    AgentRequest,
    AgentResponse,
    AgentStep,
    ChatDocFilters,
    ChatRequest,
    ChatStreamEvent,
    ChatStreamEventType,
)
from agent.session_store import InMemorySessionStore, get_session_store
from agent.system_prompt import build_system_prompt
from agent.tool_definitions import ALL_INTERNAL_TOOLS, INTERNAL_TOOL_NAMES

logger = get_logger(__name__)


class ARIAAgent:
    """Agent that runs tool-use loops with optional per-session memory."""

    def __init__(
        self,
        llm: LLMClient,
        tool_registry: ToolRegistry,
        session_store: InMemorySessionStore | None = None,
    ) -> None:
        self.llm = llm
        self.tool_registry = tool_registry
        self.internal_executor = InternalToolExecutor()
        self.session_store = session_store

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run(self, request: AgentRequest) -> AgentResponse:
        """Execute the agentic loop for a single user query and return the response."""
        user_query = request.query.strip()

        # 1. Build the combined tool list
        all_tools = self._build_tool_list(request.tools_override)
        tool_names = [t["function"]["name"] for t in all_tools]

        # 2. Build the system prompt
        system_prompt = build_system_prompt(tool_names)
        messages = self._build_messages(
            user_query=user_query,
            session_id=request.session_id,
            system_prompt=system_prompt,
        )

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
                self._persist_session_turn(
                    session_id=request.session_id,
                    user_message=user_query,
                    assistant_message=answer,
                )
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
                tool_result = await self._execute_tool(tc_name, tc_args, request.doc_filters)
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

                logger.debug(
                    "Agent tool result",
                    extra={
                        "iteration": iteration,
                        "tool_name": tc_name,
                        "duration_ms": round(duration_ms, 2),
                        "session_id": request.session_id,
                    },
                )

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

        self._persist_session_turn(
            session_id=request.session_id,
            user_message=user_query,
            assistant_message=answer,
        )

        return AgentResponse(
            answer=answer,
            steps=steps,
            tool_calls_made=tool_calls_made,
            iterations=request.max_iterations,
            session_id=request.session_id,
        )

    async def run_streaming(self, request: ChatRequest) -> AsyncIterator[ChatStreamEvent]:
        """Execute the chat loop and yield structured events for SSE clients."""
        user_message = request.message.strip()
        session_id = request.session_id

        all_tools = self._build_tool_list(request.tools_override)
        tool_names = [t["function"]["name"] for t in all_tools]
        system_prompt = build_system_prompt(tool_names)
        messages = self._build_messages(
            user_query=user_message,
            session_id=session_id,
            system_prompt=system_prompt,
        )

        tool_calls_made = 0

        for iteration in range(1, request.max_iterations + 1):
            logger.info(
                "Agent streaming iteration start",
                extra={
                    "iteration": iteration,
                    "session_id": session_id,
                    "message_count": len(messages),
                },
            )

            streamed_parts: list[str] = []
            tool_call_deltas: dict[int, dict[str, Any]] = {}

            for chunk in self.llm.chat_stream(messages=messages, tools=all_tools):
                delta = chunk.get("content") or ""
                if delta:
                    streamed_parts.append(delta)
                    yield self._make_event(
                        event_type=ChatStreamEventType.DELTA,
                        session_id=session_id,
                        iteration=iteration,
                        data={"delta": delta},
                    )

                self._merge_tool_call_deltas(
                    aggregate=tool_call_deltas,
                    deltas=chunk.get("tool_calls") or [],
                )

            assistant_dict: dict[str, Any] = {
                "role": "assistant",
                "content": "".join(streamed_parts),
            }
            tool_calls = self._finalize_tool_calls(tool_call_deltas)
            if tool_calls:
                assistant_dict["tool_calls"] = tool_calls

            if not tool_calls:
                answer = assistant_dict.get("content") or ""
                self._persist_session_turn(
                    session_id=session_id,
                    user_message=user_message,
                    assistant_message=answer,
                )
                yield self._make_event(
                    event_type=ChatStreamEventType.FINAL_ANSWER,
                    session_id=session_id,
                    iteration=iteration,
                    data={
                        "answer": answer,
                        "tool_calls_made": tool_calls_made,
                        "iterations": iteration,
                    },
                )
                yield self._make_event(
                    event_type=ChatStreamEventType.DONE,
                    session_id=session_id,
                    iteration=iteration,
                    data={
                        "tool_calls_made": tool_calls_made,
                        "iterations": iteration,
                    },
                )
                return

            messages.append(self._build_assistant_history_msg(assistant_dict))

            for tool_call in tool_calls:
                fn = tool_call.get("function", {})
                tc_id = tool_call.get("id", "")
                tc_name = fn.get("name", "")
                tc_args = self._parse_arguments(fn.get("arguments", "{}"))

                yield self._make_event(
                    event_type=ChatStreamEventType.TOOL_CALL,
                    session_id=session_id,
                    iteration=iteration,
                    data={
                        "tool_name": tc_name,
                        "tool_input": tc_args,
                        "tool_call_id": tc_id,
                    },
                )

                tool_result = await self._execute_tool(tc_name, tc_args, request.doc_filters)
                result_text = self._tool_result_to_string(tool_result)
                tool_calls_made += 1

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": result_text,
                })

                yield self._make_event(
                    event_type=ChatStreamEventType.TOOL_RESULT,
                    session_id=session_id,
                    iteration=iteration,
                    data={
                        "tool_name": tc_name,
                        "tool_call_id": tc_id,
                        "success": getattr(tool_result, "success", True),
                        "error": getattr(tool_result, "error", None),
                        "execution_ms": getattr(tool_result, "execution_ms", None),
                        "result": result_text[:2000],
                    },
                )

        logger.warning(
            "Agent streaming hit max iterations",
            extra={"max_iterations": request.max_iterations, "session_id": session_id},
        )
        messages.append({
            "role": "user",
            "content": (
                "You have reached the maximum number of tool-call iterations. "
                "Please provide the best answer you can with the information gathered so far."
            ),
        })

        final_parts: list[str] = []
        for chunk in self.llm.chat_stream(messages=messages):
            delta = chunk.get("content") or ""
            if delta:
                final_parts.append(delta)
                yield self._make_event(
                    event_type=ChatStreamEventType.DELTA,
                    session_id=session_id,
                    iteration=request.max_iterations,
                    data={"delta": delta},
                )

        answer = "".join(final_parts)
        answer = f"{answer}\n\n[Max iterations reached. Answer may be incomplete.]"
        self._persist_session_turn(
            session_id=session_id,
            user_message=user_message,
            assistant_message=answer,
        )

        yield self._make_event(
            event_type=ChatStreamEventType.FINAL_ANSWER,
            session_id=session_id,
            iteration=request.max_iterations,
            data={
                "answer": answer,
                "tool_calls_made": tool_calls_made,
                "iterations": request.max_iterations,
                "max_iterations_reached": True,
            },
        )
        yield self._make_event(
            event_type=ChatStreamEventType.DONE,
            session_id=session_id,
            iteration=request.max_iterations,
            data={
                "tool_calls_made": tool_calls_made,
                "iterations": request.max_iterations,
                "max_iterations_reached": True,
            },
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

    async def _execute_tool(
        self,
        tool_name: str,
        tool_input: dict,
        doc_filters: ChatDocFilters | None = None,
    ) -> Any:
        """Route to internal executor or MCP registry."""
        if tool_name in INTERNAL_TOOL_NAMES:
            return await self.internal_executor.execute(tool_name, tool_input, doc_filters=doc_filters)
        return await self.tool_registry.execute(tool_name, **tool_input)

    def _build_messages(self, user_query: str, session_id: str | None, system_prompt: str) -> list[dict[str, Any]]:
        """Build LLM message history from system prompt + session history + new user message."""
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        if session_id:
            messages.extend(self._get_session_messages(session_id))
        messages.append({"role": "user", "content": user_query})
        return messages

    def _get_session_store(self) -> InMemorySessionStore:
        if self.session_store is None:
            self.session_store = get_session_store()
        return self.session_store

    def _get_session_messages(self, session_id: str) -> list[dict[str, str]]:
        """Return persisted session messages in chat-completions format."""
        try:
            store = self._get_session_store()
            store.create_session(session_id)
            return store.get_messages(session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Failed to load session history; continuing without memory",
                extra={"session_id": session_id, "error": str(exc)},
            )
            return []

    def _persist_session_turn(self, session_id: str | None, user_message: str, assistant_message: str) -> None:
        """Persist one user+assistant turn for the given session."""
        if not session_id:
            return
        try:
            store = self._get_session_store()
            store.append_turn(session_id, user_message, assistant_message)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Failed to persist session history",
                extra={"session_id": session_id, "error": str(exc)},
            )

    @staticmethod
    def _make_event(
        event_type: ChatStreamEventType,
        session_id: str | None,
        iteration: int | None,
        data: dict[str, Any],
    ) -> ChatStreamEvent:
        return ChatStreamEvent(
            event_type=event_type,
            session_id=session_id,
            iteration=iteration,
            data=data,
        )

    @staticmethod
    def _merge_tool_call_deltas(aggregate: dict[int, dict[str, Any]], deltas: list[dict[str, Any]]) -> None:
        """Merge streamed tool-call deltas into complete call payloads."""
        for delta in deltas:
            idx = int(delta.get("index", 0))
            current = aggregate.setdefault(
                idx,
                {
                    "id": "",
                    "type": "function",
                    "function": {"name": "", "arguments": ""},
                },
            )

            delta_id = delta.get("id")
            if delta_id:
                current["id"] = delta_id

            fn = delta.get("function") or {}
            fn_name = fn.get("name")
            if fn_name:
                existing_name = current["function"]["name"]
                if not existing_name:
                    current["function"]["name"] = fn_name
                elif fn_name != existing_name and not existing_name.endswith(fn_name):
                    current["function"]["name"] = f"{existing_name}{fn_name}"

            fn_args = fn.get("arguments")
            if fn_args:
                current["function"]["arguments"] = f"{current['function']['arguments']}{fn_args}"

    @staticmethod
    def _finalize_tool_calls(aggregate: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
        """Convert aggregated streamed tool-call parts into sorted call list."""
        if not aggregate:
            return []

        calls: list[dict[str, Any]] = []
        for idx in sorted(aggregate):
            entry = aggregate[idx]
            if not entry.get("id"):
                entry["id"] = f"call_{idx}"
            calls.append(entry)
        return calls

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
            session_store=get_session_store(),
        )
    return _agent
