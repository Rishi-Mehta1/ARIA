from __future__ import annotations

from graph.query_models import EntityLookupResult, EntityNode, GraphPath, RelationEdge, TraversalResult
from rag.context_packer import Citation, PackedContext
from rag.fusion_context import (
    ContextFuser,
    serialize_entity_lookup,
    serialize_graph_path,
    serialize_graph_result,
    serialize_traversal,
)
from rag.models import FuserConfig


def _sample_lookup() -> EntityLookupResult:
    return EntityLookupResult(
        entity=EntityNode(name="Rishi Mehta", entity_type="PERSON", description="Researcher", doc_count=2),
        direct_relations=[
            RelationEdge(
                source="Rishi Mehta",
                target="OpenAI",
                relation="WORKS_WITH",
                context="Collaborates on AI projects.",
                doc_id="doc-1",
                chunk_id="c-1",
            )
        ],
        mentioned_in=["doc-1", "doc-2"],
        total_relations=1,
    )


def _sample_traversal() -> TraversalResult:
    nodes = [
        EntityNode(name="Rishi Mehta", entity_type="PERSON", description=None, doc_count=1),
        EntityNode(name="Gujarat", entity_type="LOCATION", description=None, doc_count=1),
    ]
    edges = [
        RelationEdge(
            source="Rishi Mehta",
            target="Gujarat",
            relation="BORN_IN",
            context="bio",
            doc_id="doc-1",
            chunk_id="c-1",
        )
    ]
    return TraversalResult(
        start_entity="Rishi Mehta",
        hop_depth=1,
        paths=[
            GraphPath(
                nodes=nodes,
                edges=edges,
                path_length=1,
                start_entity="Rishi Mehta",
                end_entity="Gujarat",
            )
        ],
        nodes=nodes,
        edges=edges,
        total_paths=1,
        traversal_ms=12,
    )


def _sample_path() -> GraphPath:
    nodes = [
        EntityNode(name="Rishi Mehta", entity_type="PERSON", description=None, doc_count=0),
        EntityNode(name="India", entity_type="LOCATION", description=None, doc_count=0),
        EntityNode(name="Gujarat", entity_type="LOCATION", description=None, doc_count=0),
    ]
    edges = [
        RelationEdge(source="Rishi Mehta", target="India", relation="FROM", context=None, doc_id="d1", chunk_id="c1"),
        RelationEdge(source="India", target="Gujarat", relation="CONTAINS", context=None, doc_id="d1", chunk_id="c2"),
    ]
    return GraphPath(
        nodes=nodes,
        edges=edges,
        path_length=2,
        start_entity="Rishi Mehta",
        end_entity="Gujarat",
    )


def _sample_rag_context(text: str = "Evidence [1].") -> PackedContext:
    citation = Citation(
        citation_index=1,
        chunk_id="chunk-1",
        doc_id="doc-1",
        filename="doc.txt",
        source_url=None,
        char_start=0,
        char_end=min(len(text), 100),
        score=0.9,
    )
    return PackedContext(
        context_string=text,
        cited_chunks=[citation],
        citation_map={1: citation},
        total_chars=len(text),
        chunks_included=1,
        chunks_dropped=0,
    )


def test_serialize_entity_lookup_contains_entity_name() -> None:
    text = serialize_entity_lookup(_sample_lookup())
    assert "Rishi Mehta" in text


def test_serialize_traversal_contains_relations() -> None:
    text = serialize_traversal(_sample_traversal())
    assert "BORN_IN" in text


def test_serialize_graph_path_shows_hops() -> None:
    text = serialize_graph_path(_sample_path())
    assert "--[FROM]-->" in text
    assert "--[CONTAINS]-->" in text


def test_serialize_none_returns_none() -> None:
    assert serialize_graph_result(None) is None


def test_fuse_both_sources_strategy_fused() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("doc context"),
        graph_result=_sample_lookup(),
        config=FuserConfig(),
    )
    assert fused.fusion_strategy == "fused"


def test_fuse_rag_only_strategy() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("only rag"),
        graph_result=None,
        config=FuserConfig(),
    )
    assert fused.fusion_strategy == "rag_only"


def test_fuse_graph_only_strategy() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=None,
        graph_result=_sample_lookup(),
        config=FuserConfig(),
    )
    assert fused.fusion_strategy == "graph_only"


def test_fuse_empty_strategy() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(query="q", rag_context=None, graph_result=None, config=FuserConfig())
    assert fused.fusion_strategy == "empty"
    assert fused.fused_context_string == "No relevant context found."


def test_fuse_respects_rag_char_budget() -> None:
    fuser = ContextFuser()
    long_rag = _sample_rag_context("A" * 500)
    fused = fuser.fuse(
        query="q",
        rag_context=long_rag,
        graph_result=None,
        config=FuserConfig(rag_char_budget=120),
    )
    assert len(fused.fused_context_string) <= 120


def test_fuse_respects_graph_char_budget() -> None:
    fuser = ContextFuser()
    lookup = _sample_lookup()
    lookup.direct_relations[0].context = "B" * 1000

    fused = fuser.fuse(
        query="q",
        rag_context=None,
        graph_result=lookup,
        config=FuserConfig(graph_char_budget=160),
    )
    assert fused.graph_chars <= 160


def test_fuse_total_chars_within_limit() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("R" * 800),
        graph_result=_sample_lookup(),
        config=FuserConfig(max_total_chars=240, rag_char_budget=200, graph_char_budget=200),
    )
    assert fused.total_chars <= 240


def test_graph_first_prepends_graph() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("doc context"),
        graph_result=_sample_lookup(),
        config=FuserConfig(graph_first=True),
    )
    assert fused.fused_context_string.find("[KNOWLEDGE GRAPH CONTEXT]") < fused.fused_context_string.find(
        "[DOCUMENT CONTEXT]"
    )


def test_document_context_header_present() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("doc context"),
        graph_result=_sample_lookup(),
        config=FuserConfig(),
    )
    assert "[DOCUMENT CONTEXT]" in fused.fused_context_string


def test_graph_context_header_present() -> None:
    fuser = ContextFuser()
    fused = fuser.fuse(
        query="q",
        rag_context=_sample_rag_context("doc context"),
        graph_result=_sample_lookup(),
        config=FuserConfig(),
    )
    assert "[KNOWLEDGE GRAPH CONTEXT]" in fused.fused_context_string
