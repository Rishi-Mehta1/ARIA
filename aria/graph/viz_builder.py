"""Builders for transforming graph domain models into visualization payloads."""

from __future__ import annotations

from graph.neo4j_store import Neo4jStore
from graph.query_models import EntityLookupResult, EntityNode, GraphPath, RelationEdge, TraversalResult
from graph.viz_models import VizEdge, VizGraph, VizNode


class VizBuilder:
    @staticmethod
    def _short_label(name: str) -> str:
        return f"{name[:30]}..." if len(name) > 30 else name

    @classmethod
    def _to_viz_node(cls, node: EntityNode) -> VizNode:
        return VizNode(
            id=node.name,
            label=cls._short_label(node.name),
            entity_type=node.entity_type,
            description=node.description,
            doc_count=node.doc_count,
            properties={},
        )

    @staticmethod
    def _to_viz_edge(edge: RelationEdge) -> VizEdge:
        return VizEdge(
            id=f"{edge.source}__{edge.relation}__{edge.target}",
            source=edge.source,
            target=edge.target,
            label=edge.relation,
            context=edge.context,
            doc_id=edge.doc_id,
            properties={"chunk_id": edge.chunk_id},
        )

    @staticmethod
    def _dedupe(nodes: list[VizNode], edges: list[VizEdge]) -> tuple[list[VizNode], list[VizEdge]]:
        node_map: dict[str, VizNode] = {}
        for node in nodes:
            node_map[node.id] = node

        edge_map: dict[str, VizEdge] = {}
        for edge in edges:
            edge_map[edge.id] = edge

        return list(node_map.values()), list(edge_map.values())

    @classmethod
    def from_traversal(cls, result: TraversalResult, layout_hint: str = "force") -> VizGraph:
        nodes = [cls._to_viz_node(node) for node in result.nodes]
        edges = [cls._to_viz_edge(edge) for edge in result.edges]
        nodes, edges = cls._dedupe(nodes, edges)

        resolved_layout = layout_hint
        if layout_hint == "force":
            resolved_layout = "radial" if int(result.hop_depth) == 1 else "force"

        return VizGraph(
            nodes=nodes,
            edges=edges,
            total_nodes=len(nodes),
            total_edges=len(edges),
            center_node=result.start_entity,
            hop_depth=int(result.hop_depth),
            layout_hint=resolved_layout,
        )

    @classmethod
    def from_entity_lookup(cls, result: EntityLookupResult) -> VizGraph:
        nodes: list[VizNode] = [cls._to_viz_node(result.entity)]
        edges: list[VizEdge] = []

        related_map: dict[str, EntityNode] = {}
        for edge in result.direct_relations:
            edges.append(cls._to_viz_edge(edge))
            if edge.source != result.entity.name:
                related_map.setdefault(
                    edge.source,
                    EntityNode(name=edge.source, entity_type="OTHER", description=None, doc_count=0),
                )
            if edge.target != result.entity.name:
                related_map.setdefault(
                    edge.target,
                    EntityNode(name=edge.target, entity_type="OTHER", description=None, doc_count=0),
                )

        nodes.extend(cls._to_viz_node(node) for node in related_map.values())
        nodes, edges = cls._dedupe(nodes, edges)

        return VizGraph(
            nodes=nodes,
            edges=edges,
            total_nodes=len(nodes),
            total_edges=len(edges),
            center_node=result.entity.name,
            hop_depth=1,
            layout_hint="radial",
        )

    @classmethod
    def from_graph_path(cls, path: GraphPath) -> VizGraph:
        nodes = [cls._to_viz_node(node) for node in path.nodes]
        edges = [cls._to_viz_edge(edge) for edge in path.edges]
        nodes, edges = cls._dedupe(nodes, edges)

        return VizGraph(
            nodes=nodes,
            edges=edges,
            total_nodes=len(nodes),
            total_edges=len(edges),
            center_node=path.start_entity,
            hop_depth=path.path_length,
            layout_hint="hierarchical",
        )

    @classmethod
    def full_graph_sample(cls, entities: list[EntityNode], neo4j_store: Neo4jStore, limit: int = 200) -> VizGraph:
        selected = sorted(entities, key=lambda item: item.doc_count, reverse=True)[:limit]

        nodes: list[VizNode] = [cls._to_viz_node(entity) for entity in selected]
        edges: list[VizEdge] = []

        for entity in selected:
            lookup = neo4j_store.lookup_entity(entity.name)
            if lookup is None:
                continue

            nodes.append(cls._to_viz_node(lookup.entity))
            for relation in lookup.direct_relations:
                edges.append(cls._to_viz_edge(relation))
                if relation.source != lookup.entity.name:
                    nodes.append(
                        VizNode(
                            id=relation.source,
                            label=cls._short_label(relation.source),
                            entity_type="OTHER",
                            description=None,
                            doc_count=0,
                            properties={},
                        )
                    )
                if relation.target != lookup.entity.name:
                    nodes.append(
                        VizNode(
                            id=relation.target,
                            label=cls._short_label(relation.target),
                            entity_type="OTHER",
                            description=None,
                            doc_count=0,
                            properties={},
                        )
                    )

        nodes, edges = cls._dedupe(nodes, edges)

        return VizGraph(
            nodes=nodes,
            edges=edges,
            total_nodes=len(nodes),
            total_edges=len(edges),
            center_node=None,
            hop_depth=None,
            layout_hint="force",
        )

    @staticmethod
    def entity_type_counts(entities: list[EntityNode]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for entity in entities:
            key = entity.entity_type or "OTHER"
            counts[key] = counts.get(key, 0) + 1
        return counts
