"""Graph + RAG context fusion utilities."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from graph.query_models import EntityLookupResult, EntityNode, GraphPath, TraversalResult
from rag.context_packer import PackedContext
from rag.models import FuserConfig


class FusedContext(BaseModel):
    query: str
    rag_context: PackedContext | None
    graph_text: str | None
    fused_context_string: str
    total_chars: int
    rag_chars: int
    graph_chars: int
    rag_chunks_used: int
    graph_entities_used: int
    graph_relations_used: int
    fusion_strategy: str


def _truncate_at_sentence_boundary(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text

    clipped = text[:max_chars]
    sentence_end = max(clipped.rfind("."), clipped.rfind("!"), clipped.rfind("?"), clipped.rfind("\n"))
    if sentence_end >= int(max_chars * 0.6):
        return clipped[: sentence_end + 1].rstrip()
    return clipped.rstrip()


def serialize_entity_lookup(result: EntityLookupResult) -> str:
    lines: list[str] = [
        f"[GRAPH] Entity: {result.entity.name} ({result.entity.entity_type})",
        f"Description: {result.entity.description or 'N/A'}",
        f"Mentioned in {len(result.mentioned_in)} document(s)",
        "Relationships:",
    ]

    if not result.direct_relations:
        lines.append("  - None")
    else:
        for edge in result.direct_relations:
            context = (edge.context or "").strip()
            if len(context) > 100:
                context = context[:100].rstrip() + "..."
            lines.append(
                f"  - {edge.source} --[{edge.relation}]--> {edge.target}  | Context: {context or 'N/A'}"
            )

    return "\n".join(lines)


def serialize_traversal(result: TraversalResult) -> str:
    lines: list[str] = [
        f"[GRAPH] Traversal from: {result.start_entity} ({result.hop_depth}-hop)",
        f"Found {len(result.nodes)} entities and {len(result.edges)} relationships:",
    ]

    if result.nodes:
        entities = ", ".join(f"{node.name} ({node.entity_type})" for node in result.nodes)
    else:
        entities = "None"
    lines.append(f"Entities: {entities}")
    lines.append("Relationships:")

    max_edges = 20
    for edge in result.edges[:max_edges]:
        lines.append(f"  - {edge.source} --[{edge.relation}]--> {edge.target}")

    if len(result.edges) > max_edges:
        lines.append(f"  - ... truncated {len(result.edges) - max_edges} additional relationship(s)")

    return "\n".join(lines)


def serialize_graph_path(path: GraphPath) -> str:
    start = path.start_entity
    end = path.end_entity or (path.nodes[-1].name if path.nodes else "unknown")

    if path.nodes and path.edges and len(path.nodes) >= len(path.edges) + 1:
        segments = [path.nodes[0].name]
        for idx, edge in enumerate(path.edges):
            next_node = path.nodes[idx + 1].name
            segments.append(f"--[{edge.relation}]--> {next_node}")
        path_text = " ".join(segments)
    elif path.edges:
        path_text = " ".join(
            f"{edge.source} --[{edge.relation}]--> {edge.target}" for edge in path.edges
        )
    elif path.nodes:
        path_text = " -> ".join(node.name for node in path.nodes)
    else:
        path_text = "No path details available"

    return (
        f"[GRAPH] Connection: {start} -> {end} ({path.path_length} hops)\n"
        f"Path: {path_text}"
    )


def serialize_graph_result(result: Any) -> str | None:
    if result is None:
        return None

    if isinstance(result, EntityLookupResult):
        return serialize_entity_lookup(result)
    if isinstance(result, TraversalResult):
        return serialize_traversal(result)
    if isinstance(result, GraphPath):
        return serialize_graph_path(result)
    if isinstance(result, list):
        if not result:
            return None
        if all(isinstance(item, EntityNode) for item in result):
            listing = ", ".join(f"{item.name} ({item.entity_type})" for item in result)
            return f"[GRAPH] Entity list ({len(result)}): {listing}"
        return f"[GRAPH] List result: {result}"
    if isinstance(result, dict):
        if not result:
            return None
        if {"entity_count", "relation_count"}.issubset(set(result.keys())):
            return (
                "[GRAPH] Graph stats:\n"
                f"Entities: {int(result.get('entity_count', 0))}\n"
                f"Documents: {int(result.get('doc_count', 0))}\n"
                f"Relationships: {int(result.get('relation_count', 0))}"
            )
        return f"[GRAPH] {result}"

    return f"[GRAPH] {result}"


def _count_graph_usage(graph_result: Any) -> tuple[int, int]:
    if graph_result is None:
        return 0, 0

    if isinstance(graph_result, EntityLookupResult):
        return 1, len(graph_result.direct_relations)

    if isinstance(graph_result, TraversalResult):
        return len(graph_result.nodes), len(graph_result.edges)

    if isinstance(graph_result, GraphPath):
        return len(graph_result.nodes), len(graph_result.edges)

    if isinstance(graph_result, list) and all(isinstance(item, EntityNode) for item in graph_result):
        return len(graph_result), 0

    if isinstance(graph_result, dict):
        return int(graph_result.get("entity_count", 0) or 0), int(graph_result.get("relation_count", 0) or 0)

    return 0, 0


class ContextFuser:
    def fuse(
        self,
        query: str,
        rag_context: PackedContext | None,
        graph_result: Any,
        config: FuserConfig,
    ) -> FusedContext:
        graph_text_raw = serialize_graph_result(graph_result)
        graph_text = _truncate_at_sentence_boundary(graph_text_raw or "", config.graph_char_budget) if graph_text_raw else None

        rag_text_raw = rag_context.context_string if rag_context else ""
        rag_text = _truncate_at_sentence_boundary(rag_text_raw, config.rag_char_budget) if rag_context else ""

        if rag_context and graph_text:
            strategy = "fused"
        elif rag_context:
            strategy = "rag_only"
        elif graph_text:
            strategy = "graph_only"
        else:
            strategy = "empty"

        if strategy == "fused":
            if config.graph_first:
                fused_text = (
                    f"[KNOWLEDGE GRAPH CONTEXT]\n{graph_text}\n\n"
                    f"[DOCUMENT CONTEXT]\n{rag_text}"
                )
            else:
                fused_text = (
                    f"[DOCUMENT CONTEXT]\n{rag_text}\n\n"
                    f"[KNOWLEDGE GRAPH CONTEXT]\n{graph_text}"
                )
        elif strategy == "rag_only":
            fused_text = rag_text
        elif strategy == "graph_only":
            fused_text = f"[KNOWLEDGE GRAPH CONTEXT]\n{graph_text}"
        else:
            fused_text = "No relevant context found."

        if len(fused_text) > config.max_total_chars:
            fused_text = _truncate_at_sentence_boundary(fused_text, config.max_total_chars)

        graph_entities_used, graph_relations_used = _count_graph_usage(graph_result)

        return FusedContext(
            query=query,
            rag_context=rag_context,
            graph_text=graph_text,
            fused_context_string=fused_text,
            total_chars=len(fused_text),
            rag_chars=len(rag_text),
            graph_chars=len(graph_text or ""),
            rag_chunks_used=rag_context.chunks_included if rag_context else 0,
            graph_entities_used=graph_entities_used,
            graph_relations_used=graph_relations_used,
            fusion_strategy=strategy,
        )


_context_fuser: ContextFuser | None = None


def get_context_fuser() -> ContextFuser:
    global _context_fuser
    if _context_fuser is None:
        _context_fuser = ContextFuser()
    return _context_fuser
