from __future__ import annotations

from graph.query_models import EntityLookupResult, EntityNode, GraphPath, RelationEdge, TraversalResult
from graph.viz_builder import VizBuilder


def _edge(source: str, relation: str, target: str) -> RelationEdge:
    return RelationEdge(
        source=source,
        target=target,
        relation=relation,
        context="ctx",
        doc_id="doc-1",
        chunk_id="chunk-1",
    )


def _node(name: str, entity_type: str = "PERSON", doc_count: int = 1) -> EntityNode:
    return EntityNode(name=name, entity_type=entity_type, description=None, doc_count=doc_count)


def _traversal() -> TraversalResult:
    return TraversalResult(
        start_entity="A",
        hop_depth=2,
        paths=[],
        nodes=[_node("A"), _node("B"), _node("C")],
        edges=[_edge("A", "KNOWS", "B"), _edge("B", "LIVES_IN", "C")],
        total_paths=1,
        traversal_ms=12,
    )


def test_from_traversal_node_count() -> None:
    viz = VizBuilder.from_traversal(_traversal())
    assert viz.total_nodes == 3


def test_from_traversal_edge_ids_unique() -> None:
    result = _traversal()
    result.edges.append(_edge("A", "KNOWS", "B"))
    viz = VizBuilder.from_traversal(result)
    ids = [edge.id for edge in viz.edges]
    assert len(ids) == len(set(ids))


def test_from_traversal_center_node() -> None:
    viz = VizBuilder.from_traversal(_traversal())
    assert viz.center_node == "A"


def test_from_traversal_label_truncated() -> None:
    long_name = "ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890LONG"
    result = TraversalResult(
        start_entity=long_name,
        hop_depth=1,
        paths=[],
        nodes=[_node(long_name)],
        edges=[],
        total_paths=0,
        traversal_ms=4,
    )
    viz = VizBuilder.from_traversal(result)
    assert viz.nodes[0].label.endswith("...")


def test_from_entity_lookup_star_layout() -> None:
    lookup = EntityLookupResult(
        entity=_node("OpenAI", "ORGANIZATION", 3),
        direct_relations=[_edge("OpenAI", "FOUNDED_BY", "Sam Altman")],
        mentioned_in=["doc-1"],
        total_relations=1,
    )
    viz = VizBuilder.from_entity_lookup(lookup)
    assert viz.layout_hint == "radial"


def test_from_graph_path_hierarchical() -> None:
    path = GraphPath(
        nodes=[_node("A"), _node("B"), _node("C")],
        edges=[_edge("A", "R1", "B"), _edge("B", "R2", "C")],
        path_length=2,
        start_entity="A",
        end_entity="C",
    )
    viz = VizBuilder.from_graph_path(path)
    assert viz.layout_hint == "hierarchical"


def test_from_graph_path_node_order() -> None:
    path = GraphPath(
        nodes=[_node("A"), _node("B"), _node("C")],
        edges=[_edge("A", "R1", "B"), _edge("B", "R2", "C")],
        path_length=2,
        start_entity="A",
        end_entity="C",
    )
    viz = VizBuilder.from_graph_path(path)
    assert [node.id for node in viz.nodes] == ["A", "B", "C"]


def test_viz_edge_id_format() -> None:
    viz = VizBuilder.from_traversal(_traversal())
    assert viz.edges[0].id == f"{viz.edges[0].source}__{viz.edges[0].label}__{viz.edges[0].target}"


def test_deduplication_nodes() -> None:
    result = TraversalResult(
        start_entity="A",
        hop_depth=2,
        paths=[],
        nodes=[_node("A"), _node("B"), _node("A")],
        edges=[_edge("A", "R", "B")],
        total_paths=2,
        traversal_ms=3,
    )
    viz = VizBuilder.from_traversal(result)
    assert len(viz.nodes) == 2


def test_deduplication_edges() -> None:
    result = TraversalResult(
        start_entity="A",
        hop_depth=2,
        paths=[],
        nodes=[_node("A"), _node("B")],
        edges=[_edge("A", "R", "B"), _edge("A", "R", "B")],
        total_paths=2,
        traversal_ms=3,
    )
    viz = VizBuilder.from_traversal(result)
    assert len(viz.edges) == 1


def test_entity_type_counts_correct() -> None:
    entities = [
        _node("p1", "PERSON"),
        _node("p2", "PERSON"),
        _node("p3", "PERSON"),
        _node("o1", "ORGANIZATION"),
        _node("o2", "ORGANIZATION"),
    ]
    counts = VizBuilder.entity_type_counts(entities)
    assert counts == {"PERSON": 3, "ORGANIZATION": 2}


def test_empty_traversal_returns_empty_viz_graph() -> None:
    result = TraversalResult(
        start_entity="A",
        hop_depth=1,
        paths=[],
        nodes=[],
        edges=[],
        total_paths=0,
        traversal_ms=1,
    )
    viz = VizBuilder.from_traversal(result)
    assert viz.nodes == []
    assert viz.edges == []
