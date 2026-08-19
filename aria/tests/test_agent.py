"""Tests for the ARIA agent core, executor, models, and endpoints."""

from __future__ import annotations

from datetime import timedelta
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent.core import ARIAAgent
from agent.executor import InternalToolExecutor
from agent.models import AgentRequest, AgentResponse, AgentStep, ChatDocFilters, ToolCallRecord
from agent.session_store import InMemorySessionStore, now_utc
from agent.system_prompt import AGENT_SYSTEM_PROMPT, build_system_prompt
from agent.tool_definitions import (
    ALL_INTERNAL_TOOLS,
    INTERNAL_TOOL_NAMES,
    get_internal_tool_descriptions,
)
from tools.base import ToolResult
from tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def test_agent_request_defaults():
    req = AgentRequest(query="hello")
    assert req.max_iterations == 10
    assert req.session_id is None
    assert req.tools_override is None


def test_agent_request_tools_override():
    req = AgentRequest(query="hello", tools_override=["rag_search"])
    assert req.tools_override == ["rag_search"]


def test_agent_response_shape():
    resp = AgentResponse(answer="done", steps=[], tool_calls_made=0, iterations=1)
    assert resp.answer == "done"
    assert resp.iterations == 1


def test_agent_step_defaults():
    step = AgentStep(iteration=1)
    assert step.was_final is False
    assert step.thought is None
    assert step.tool_name is None


def test_tool_call_record():
    rec = ToolCallRecord(tool_name="rag_search", input={}, output="ok", success=True, duration_ms=50.0)
    assert rec.success is True


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------


def test_internal_tool_names():
    assert INTERNAL_TOOL_NAMES == {"rag_search", "graph_query", "fusion_search"}


def test_all_internal_tools_count():
    assert len(ALL_INTERNAL_TOOLS) == 3


def test_each_internal_tool_has_required_fields():
    for tool in ALL_INTERNAL_TOOLS:
        assert tool["type"] == "function"
        fn = tool["function"]
        assert "name" in fn
        assert "description" in fn
        assert "parameters" in fn
        assert "query" in fn["parameters"]["required"]


def test_get_internal_tool_descriptions():
    descs = get_internal_tool_descriptions()
    assert len(descs) == 3
    names = {d["name"] for d in descs}
    assert names == INTERNAL_TOOL_NAMES


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------


def test_system_prompt_contains_rules():
    assert "NEVER fabricate" in AGENT_SYSTEM_PROMPT
    assert "rag_search" in AGENT_SYSTEM_PROMPT


def test_build_system_prompt_includes_tool_names():
    prompt = build_system_prompt(["rag_search", "web_search"])
    assert "- rag_search" in prompt
    assert "- web_search" in prompt
    assert "Available tools" in prompt


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_executor_unknown_tool():
    executor = InternalToolExecutor()
    result = await executor.execute("nonexistent_tool", {})
    assert result.success is False
    assert "Unknown internal tool" in result.error


@pytest.mark.asyncio
async def test_executor_rag_search():
    executor = InternalToolExecutor()

    mock_packed = MagicMock()
    mock_packed.context_string = "Some document content about AI"

    mock_context = MagicMock()
    mock_context.strategy = "hybrid"
    mock_context.chunks_retrieved = 10
    mock_context.chunks_after_rerank = 3
    mock_context.packed = mock_packed

    with patch("rag.searcher.get_searcher") as mock_get:
        mock_searcher = MagicMock()
        mock_searcher.retrieve_and_rerank = AsyncMock(return_value=mock_context)
        mock_get.return_value = mock_searcher

        result = await executor.execute("rag_search", {"query": "what is AI?"})

    assert result.success is True
    assert "AI" in result.result


@pytest.mark.asyncio
async def test_executor_graph_query():
    executor = InternalToolExecutor()

    mock_nl_result = MagicMock()
    mock_nl_result.intent.intent = "entity_lookup"
    mock_nl_result.intent.confidence = 0.95
    mock_nl_result.resolved_entities = ["Albert Einstein"]
    mock_nl_result.unresolved = []
    mock_nl_result.cypher_used = "MATCH (e:Entity {name: 'Albert Einstein'}) RETURN e"
    mock_nl_result.result = {"name": "Albert Einstein", "type": "PERSON"}

    with patch("graph.nl_translator.get_nl_translator") as mock_get:
        mock_translator = MagicMock()
        mock_translator.execute = MagicMock(return_value=mock_nl_result)
        mock_get.return_value = mock_translator

        result = await executor.execute("graph_query", {"query": "Who is Albert Einstein?"})

    assert result.success is True
    assert "Einstein" in result.result


@pytest.mark.asyncio
async def test_executor_fusion_search():
    executor = InternalToolExecutor()

    mock_fusion_resp = MagicMock()
    mock_fusion_resp.fusion_strategy = "fused"
    mock_fusion_resp.rag_chunks_used = 3
    mock_fusion_resp.graph_entities_used = 2
    mock_fusion_resp.graph_relations_used = 4
    mock_fusion_resp.answer = "Fusion result about quantum physics."

    with patch("rag.fusion_pipeline.get_fusion_pipeline") as mock_get:
        mock_pipeline = MagicMock()
        mock_pipeline.run = AsyncMock(return_value=mock_fusion_resp)
        mock_get.return_value = mock_pipeline

        result = await executor.execute("fusion_search", {"query": "quantum physics"})

    assert result.success is True
    assert "quantum" in result.result.lower()


@pytest.mark.asyncio
async def test_executor_handles_exception_gracefully():
    executor = InternalToolExecutor()

    with patch("rag.searcher.get_searcher") as mock_get:
        mock_searcher = MagicMock()
        mock_searcher.retrieve_and_rerank = AsyncMock(side_effect=RuntimeError("DB down"))
        mock_get.return_value = mock_searcher

        result = await executor.execute("rag_search", {"query": "test"})

    assert result.success is False
    assert "DB down" in result.error


# ---------------------------------------------------------------------------
# Agent core — tool-use loop
# ---------------------------------------------------------------------------


def _make_agent(llm_responses: list[dict]) -> ARIAAgent:
    """Create an agent with a mock LLM that returns canned responses in order."""
    mock_llm = MagicMock()
    mock_llm.model = "test-model"
    call_count = {"n": 0}

    def chat_side_effect(*args, **kwargs):
        idx = call_count["n"]
        call_count["n"] += 1
        return llm_responses[idx]

    mock_llm.chat = MagicMock(side_effect=chat_side_effect)
    registry = ToolRegistry()
    return ARIAAgent(llm=mock_llm, tool_registry=registry)


@pytest.mark.asyncio
async def test_agent_direct_answer_no_tools():
    """LLM answers immediately without calling any tools."""
    agent = _make_agent([
        {"role": "assistant", "content": "The answer is 42.", "reasoning_details": None},
    ])
    request = AgentRequest(query="What is the answer?")
    response = await agent.run(request)

    assert response.answer == "The answer is 42."
    assert response.tool_calls_made == 0
    assert response.iterations == 1
    assert len(response.steps) == 1
    assert response.steps[0].was_final is True


@pytest.mark.asyncio
async def test_agent_single_tool_call():
    """LLM calls one tool, gets result, then produces final answer."""
    agent = _make_agent([
        # Iteration 1: LLM asks to call rag_search
        {
            "role": "assistant",
            "content": "",
            "reasoning_details": "I should search documents.",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "rag_search",
                        "arguments": json.dumps({"query": "what is ARIA?"}),
                    },
                }
            ],
        },
        # Iteration 2: LLM produces final answer
        {
            "role": "assistant",
            "content": "ARIA is an Agentic Research & Intelligence Assistant.",
            "reasoning_details": None,
        },
    ])

    # Patch the internal executor
    with patch.object(agent.internal_executor, "execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = ToolResult(
            tool_name="rag_search",
            success=True,
            result="ARIA is a FastAPI backend for RAG.",
            execution_ms=100,
        )
        request = AgentRequest(query="What is ARIA?")
        response = await agent.run(request)

    assert response.tool_calls_made == 1
    assert response.iterations == 2
    assert "ARIA" in response.answer
    assert any(s.tool_name == "rag_search" for s in response.steps)
    assert response.steps[-1].was_final is True


@pytest.mark.asyncio
async def test_agent_max_iterations_guard():
    """Agent hits max_iterations and returns a partial answer."""
    # Every response asks for another tool call — agent must stop at max_iterations
    tool_call_response = {
        "role": "assistant",
        "content": "",
        "reasoning_details": None,
        "tool_calls": [
            {
                "id": "call_loop",
                "type": "function",
                "function": {
                    "name": "rag_search",
                    "arguments": json.dumps({"query": "keep searching"}),
                },
            }
        ],
    }
    # max_iterations=3 means 3 loop iterations, then a final LLM call
    final_answer = {
        "role": "assistant",
        "content": "Best I can do with what I have.",
        "reasoning_details": None,
    }
    # 3 tool-call responses + 1 final
    agent = _make_agent([tool_call_response, tool_call_response, tool_call_response, final_answer])

    with patch.object(agent.internal_executor, "execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = ToolResult(
            tool_name="rag_search",
            success=True,
            result="Still searching...",
            execution_ms=50,
        )
        request = AgentRequest(query="infinite loop", max_iterations=3)
        response = await agent.run(request)

    assert response.iterations == 3
    assert response.tool_calls_made == 3
    assert "[Max iterations reached" in response.answer


@pytest.mark.asyncio
async def test_agent_tools_override_filters():
    """tools_override restricts which tools the agent sees."""
    agent = _make_agent([
        {"role": "assistant", "content": "done", "reasoning_details": None},
    ])
    request = AgentRequest(query="test", tools_override=["rag_search"])
    response = await agent.run(request)
    # Verify the LLM was called with only 1 tool
    call_kwargs = agent.llm.chat.call_args
    tools_sent = call_kwargs.kwargs.get("tools") or call_kwargs[1].get("tools", [])
    assert len(tools_sent) == 1
    assert tools_sent[0]["function"]["name"] == "rag_search"


@pytest.mark.asyncio
async def test_agent_preserves_reasoning_details():
    """reasoning_details from LLM response appear as thought in steps."""
    agent = _make_agent([
        {
            "role": "assistant",
            "content": "Here's the answer.",
            "reasoning_details": "I thought about this carefully.",
        },
    ])
    request = AgentRequest(query="think hard")
    response = await agent.run(request)

    assert response.steps[0].thought == "I thought about this carefully."


@pytest.mark.asyncio
async def test_agent_tool_error_does_not_crash_loop():
    """If a tool returns an error, the loop continues gracefully."""
    agent = _make_agent([
        # Iteration 1: call a tool
        {
            "role": "assistant",
            "content": "",
            "reasoning_details": None,
            "tool_calls": [
                {
                    "id": "call_err",
                    "type": "function",
                    "function": {
                        "name": "rag_search",
                        "arguments": json.dumps({"query": "test"}),
                    },
                }
            ],
        },
        # Iteration 2: LLM sees the error and answers
        {
            "role": "assistant",
            "content": "I could not find the answer due to a search error.",
            "reasoning_details": None,
        },
    ])

    with patch.object(agent.internal_executor, "execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = ToolResult(
            tool_name="rag_search",
            success=False,
            result=None,
            error="Connection timeout",
            execution_ms=5000,
        )
        request = AgentRequest(query="test")
        response = await agent.run(request)

    assert response.iterations == 2
    assert "error" in response.answer.lower() or "could not" in response.answer.lower()


@pytest.mark.asyncio
async def test_agent_mcp_tool_routing():
    """Tool calls for MCP tools route through the ToolRegistry, not InternalToolExecutor."""
    mock_llm = MagicMock()
    mock_llm.model = "test-model"

    call_count = {"n": 0}
    responses = [
        {
            "role": "assistant",
            "content": "",
            "reasoning_details": None,
            "tool_calls": [
                {
                    "id": "call_mcp",
                    "type": "function",
                    "function": {
                        "name": "echo",
                        "arguments": json.dumps({"message": "hello"}),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": "Echo returned: hello",
            "reasoning_details": None,
        },
    ]

    def chat_side_effect(*args, **kwargs):
        idx = call_count["n"]
        call_count["n"] += 1
        return responses[idx]

    mock_llm.chat = MagicMock(side_effect=chat_side_effect)

    registry = ToolRegistry()
    agent = ARIAAgent(llm=mock_llm, tool_registry=registry)

    with patch.object(registry, "execute", new_callable=AsyncMock) as mock_reg_exec:
        mock_reg_exec.return_value = ToolResult(
            tool_name="echo",
            success=True,
            result="hello",
            execution_ms=5,
        )
        request = AgentRequest(query="echo hello")
        response = await agent.run(request)

    # MCP tool should have been called through the registry
    mock_reg_exec.assert_called_once_with("echo", message="hello")
    assert response.tool_calls_made == 1


# ---------------------------------------------------------------------------
# Session memory and doc-filter behavior
# ---------------------------------------------------------------------------


def test_session_store_create_and_get_session():
    store = InMemorySessionStore(max_messages=10, max_tokens=1000, ttl_seconds=0)

    created = store.create_session("session-a")
    loaded = store.get_session("session-a")

    assert created.session_id == "session-a"
    assert loaded is not None
    assert loaded.session_id == "session-a"
    assert loaded.message_count == 0


def test_session_store_sliding_window_trim():
    store = InMemorySessionStore(max_messages=4, max_tokens=10000, ttl_seconds=0)

    store.append_turn("session-a", "u1", "a1")
    store.append_turn("session-a", "u2", "a2")
    store.append_turn("session-a", "u3", "a3")

    session = store.get_session("session-a")
    assert session is not None
    assert session.message_count == 4
    assert [message.content for message in session.messages] == ["u2", "a2", "u3", "a3"]


def test_session_store_list_sorted_by_updated_at():
    store = InMemorySessionStore(max_messages=10, max_tokens=1000, ttl_seconds=0)

    store.append_turn("older", "hello", "world")
    store.append_turn("newer", "hello2", "world2")

    now = now_utc()
    store._sessions["older"].updated_at = now - timedelta(seconds=10)
    store._sessions["newer"].updated_at = now

    listed = store.list_sessions(limit=10)

    assert len(listed) == 2
    assert listed[0].session_id == "newer"
    assert listed[1].session_id == "older"


@pytest.mark.asyncio
async def test_agent_persists_session_turn():
    mock_llm = MagicMock()
    mock_llm.model = "test-model"
    mock_llm.chat = MagicMock(return_value={"role": "assistant", "content": "hello back", "reasoning_details": None})

    store = InMemorySessionStore(max_messages=24, max_tokens=6000, ttl_seconds=0)
    agent = ARIAAgent(llm=mock_llm, tool_registry=ToolRegistry(), session_store=store)

    request = AgentRequest(query="hello", session_id="thread-1")
    response = await agent.run(request)

    assert response.answer == "hello back"
    persisted = store.get_session("thread-1")
    assert persisted is not None
    assert persisted.message_count == 2
    assert persisted.messages[0].content == "hello"
    assert persisted.messages[1].content == "hello back"


@pytest.mark.asyncio
async def test_agent_passes_doc_filters_to_internal_executor():
    agent = _make_agent([
        {
            "role": "assistant",
            "content": "",
            "reasoning_details": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "rag_search",
                        "arguments": json.dumps({"query": "find docs"}),
                    },
                }
            ],
        },
        {"role": "assistant", "content": "done", "reasoning_details": None},
    ])

    with patch.object(agent.internal_executor, "execute", new_callable=AsyncMock) as mock_exec:
        mock_exec.return_value = ToolResult(
            tool_name="rag_search",
            success=True,
            result="ok",
            execution_ms=10,
        )

        request = AgentRequest(
            query="find docs",
            doc_filters=ChatDocFilters(doc_ids=["doc-1"], doc_types=["pdf"], filename="report"),
        )
        await agent.run(request)

    forwarded = mock_exec.call_args.kwargs.get("doc_filters")
    assert forwarded is not None
    assert forwarded.doc_ids == ["doc-1"]
    assert forwarded.doc_types == ["pdf"]
    assert forwarded.filename == "report"
