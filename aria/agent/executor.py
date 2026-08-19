"""Internal tool executor — routes rag_search / graph_query / fusion_search.

These tools need request-scoped pipeline and DB handles and therefore
cannot live in the shared ToolRegistry.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from pydantic import BaseModel

from agent.models import ChatDocFilters
from core.logger import get_logger
from tools.base import ToolResult

logger = get_logger(__name__)


def _serialize(obj: Any) -> str:
    """Best-effort stringify for tool output the LLM can read."""
    if obj is None:
        return "No results found."
    if isinstance(obj, str):
        return obj
    if isinstance(obj, BaseModel):
        return obj.model_dump_json(indent=2)
    if isinstance(obj, dict):
        return json.dumps(obj, indent=2, default=str)
    if isinstance(obj, list):
        parts = []
        for item in obj:
            if isinstance(item, BaseModel):
                parts.append(item.model_dump_json(indent=2))
            else:
                parts.append(str(item))
        return "\n".join(parts) if parts else "No results found."
    return str(obj)


class InternalToolExecutor:
    """Routes rag_search / graph_query / fusion_search calls to the correct pipeline."""

    async def execute(
        self,
        tool_name: str,
        tool_input: dict,
        doc_filters: ChatDocFilters | None = None,
    ) -> ToolResult:
        """Dispatch to the appropriate internal pipeline and return a ToolResult."""
        start = time.perf_counter()
        try:
            if tool_name == "rag_search":
                output = await self._run_rag_search(tool_input, doc_filters)
            elif tool_name == "graph_query":
                output = await self._run_graph_query(tool_input)
            elif tool_name == "fusion_search":
                output = await self._run_fusion_search(tool_input)
            else:
                return ToolResult(
                    tool_name=tool_name,
                    success=False,
                    result=None,
                    error=f"Unknown internal tool: {tool_name}",
                    execution_ms=0,
                )

            elapsed = int((time.perf_counter() - start) * 1000)
            logger.info(
                "Internal tool executed",
                extra={"tool_name": tool_name, "execution_ms": elapsed},
            )
            return ToolResult(
                tool_name=tool_name,
                success=True,
                result=output,
                execution_ms=elapsed,
            )

        except Exception as exc:  # noqa: BLE001
            elapsed = int((time.perf_counter() - start) * 1000)
            logger.error(
                "Internal tool execution failed",
                extra={"tool_name": tool_name, "error": str(exc)},
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=str(exc),
                execution_ms=elapsed,
            )

    # ------------------------------------------------------------------
    # RAG search
    # ------------------------------------------------------------------

    async def _run_rag_search(self, tool_input: dict, doc_filters: ChatDocFilters | None = None) -> str:
        """Run retrieve-and-rerank, then pack context into a readable string."""
        from rag.models import RAGRequest, SearchFilter
        from rag.searcher import get_searcher

        query = tool_input["query"]
        top_k = int(tool_input.get("top_k", 5))
        doc_id = tool_input.get("doc_id")

        if doc_id:
            filters = SearchFilter(doc_ids=[doc_id])
        else:
            filters = SearchFilter(
                doc_ids=(doc_filters.doc_ids if doc_filters else None),
                doc_types=(doc_filters.doc_types if doc_filters else None),
                filename=(doc_filters.filename if doc_filters else None),
            )
        rag_request = RAGRequest(
            query=query,
            top_k=top_k,
            top_n_rerank=min(top_k, 5),
            filters=filters,
        )

        searcher = get_searcher()
        rag_context = await searcher.retrieve_and_rerank(rag_request)

        # Build a human-readable summary the LLM can consume
        lines: list[str] = [f"RAG search for: {query}", f"Strategy: {rag_context.strategy}"]
        lines.append(f"Chunks retrieved: {rag_context.chunks_retrieved}, after rerank: {rag_context.chunks_after_rerank}")
        if rag_context.packed.context_string:
            lines.append("")
            lines.append(rag_context.packed.context_string)
        else:
            lines.append("No relevant chunks found.")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Graph query
    # ------------------------------------------------------------------

    async def _run_graph_query(self, tool_input: dict) -> str:
        """Run the NL translator against Neo4j and return a readable result."""
        from graph.nl_translator import get_nl_translator

        query = tool_input["query"]
        loop = asyncio.get_running_loop()
        translator = get_nl_translator()
        nl_result = await loop.run_in_executor(None, translator.execute, query)

        lines: list[str] = [
            f"Graph query: {query}",
            f"Intent: {nl_result.intent.intent} (confidence {nl_result.intent.confidence:.2f})",
            f"Resolved entities: {nl_result.resolved_entities}",
        ]
        if nl_result.unresolved:
            lines.append(f"Unresolved entities: {nl_result.unresolved}")
        if nl_result.cypher_used:
            lines.append(f"Cypher: {nl_result.cypher_used}")
        lines.append("")
        lines.append(_serialize(nl_result.result))
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Fusion search
    # ------------------------------------------------------------------

    async def _run_fusion_search(self, tool_input: dict) -> str:
        """Run the full fusion pipeline (RAG + graph concurrently)."""
        from rag.fusion_pipeline import FusionRequest, get_fusion_pipeline

        query = tool_input["query"]
        top_k = int(tool_input.get("top_k", 5))

        fusion_request = FusionRequest(
            query=query,
            top_k=top_k,
            top_n_rerank=min(top_k, 5),
        )

        pipeline = get_fusion_pipeline()
        fusion_response = await pipeline.run(fusion_request)

        lines: list[str] = [
            f"Fusion search for: {query}",
            f"Strategy: {fusion_response.fusion_strategy}",
            f"RAG chunks used: {fusion_response.rag_chunks_used}",
            f"Graph entities: {fusion_response.graph_entities_used}, relations: {fusion_response.graph_relations_used}",
            "",
            fusion_response.answer,
        ]
        return "\n".join(lines)
