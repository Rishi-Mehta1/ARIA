"""Neo4j persistence for graph entities and relationships."""

from __future__ import annotations

import time

from pydantic import BaseModel

from core.database import get_neo4j_driver
from core.logger import get_logger
from graph.cypher_builder import CypherBuilder
from graph.models import ExtractionResult, GraphQueryError
from graph.query_models import (
    EntityLookupResult,
    EntityNode,
    GraphPath,
    GraphSearchRequest,
    RelationEdge,
    TraversalResult,
)
from ingestion.models import DocumentRecord

logger = get_logger(__name__)


class GraphUpsertStats(BaseModel):
    doc_id: str
    entities_upserted: int
    relations_upserted: int
    chunks_processed: int
    duration_ms: int


class Neo4jStore:
    def __init__(self) -> None:
        self.driver = get_neo4j_driver()

    @staticmethod
    def _entity_node_from_neo4j(entity_node, doc_count: int = 0) -> EntityNode:
        return EntityNode(
            name=str(entity_node.get("name", "")),
            entity_type=str(entity_node.get("entity_type", "OTHER")),
            description=entity_node.get("description"),
            doc_count=int(doc_count),
        )

    @staticmethod
    def _safe_node_name(node, fallback: str = "") -> str:
        if node is None:
            return fallback
        if isinstance(node, dict):
            return str(node.get("name", fallback))
        getter = getattr(node, "get", None)
        if callable(getter):
            try:
                return str(getter("name", fallback))
            except Exception:  # noqa: BLE001
                return fallback
        return str(getattr(node, "name", fallback))

    @staticmethod
    def _safe_rel_props(rel) -> tuple[str, dict]:
        # Neo4j rows can surface relationships as native objects, dict-like wrappers,
        # or tuple forms depending on hydration and serialization path.
        if isinstance(rel, tuple):
            rel_type = "RELATED_TO"
            rel_props: dict = {}

            for item in rel:
                if isinstance(item, str) and rel_type == "RELATED_TO":
                    rel_type = item
                    continue

                if isinstance(item, dict):
                    # Ignore node-shaped dicts and only capture relationship-like properties.
                    if {"name", "entity_type"}.issubset(set(item.keys())):
                        continue
                    rel_props.update(item)

            if "type" not in rel_props:
                rel_props = {**rel_props, "type": rel_type}
            return rel_type, rel_props

        if isinstance(rel, dict):
            rel_type = str(rel.get("type", "RELATED_TO"))
            return rel_type, rel

        getter = getattr(rel, "get", None)
        if callable(getter):
            try:
                rel_type = str(getter("type", "RELATED_TO"))
                rel_props = {
                    "type": rel_type,
                    "context": getter("context"),
                    "doc_id": getter("doc_id", ""),
                    "chunk_id": getter("chunk_id", ""),
                }
                return rel_type, rel_props
            except Exception as exc:  # noqa: BLE001
                logger.debug(
                    "Failed to extract relation properties; using defaults",
                    extra={"error": str(exc)},
                )

        return "RELATED_TO", {}

    @classmethod
    def _relation_edge_from_rel(cls, rel, source_name: str, target_name: str) -> RelationEdge:
        rel_type, rel_props = cls._safe_rel_props(rel)
        return RelationEdge(
            source=source_name,
            target=target_name,
            relation=rel_type,
            context=rel_props.get("context"),
            doc_id=str(rel_props.get("doc_id", "")),
            chunk_id=str(rel_props.get("chunk_id", "")),
        )

    @staticmethod
    def _edge_key(edge: RelationEdge) -> tuple[str, str, str]:
        return (edge.source, edge.target, edge.relation)

    @staticmethod
    def _normalize_filter_values(values: list[str] | None) -> set[str] | None:
        if not values:
            return None
        normalized = {value.strip().upper() for value in values if value and value.strip()}
        return normalized or None

    def upsert_document_node(self, doc_record: DocumentRecord) -> None:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        with self.driver.session() as session:
            session.run(
                """
                MERGE (d:Document {doc_id: $doc_id})
                SET d.filename = $filename,
                    d.doc_type = $doc_type,
                    d.created_at = $created_at,
                    d.source_url = $source_url
                """,
                {
                    "doc_id": doc_record.doc_id,
                    "filename": doc_record.filename,
                    "doc_type": doc_record.doc_type.value,
                    "created_at": doc_record.created_at.isoformat(),
                    "source_url": doc_record.source_url,
                },
            )

    def upsert_entities_and_relations(self, results: list[ExtractionResult]) -> GraphUpsertStats:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        start = time.perf_counter()
        doc_id = results[0].doc_id if results else ""

        entity_keys: set[tuple[str, str]] = set()
        relation_keys: set[tuple[str, str, str, str]] = set()

        def _tx_run(tx):
            for result in results:
                for entity in result.entities:
                    entity_keys.add((entity.name, entity.entity_type.value))
                    tx.run(
                        """
                        MERGE (e:Entity {name: $name})
                        SET e.entity_type = $entity_type,
                            e.description = $description
                        """,
                        {
                            "name": entity.name,
                            "entity_type": entity.entity_type.value,
                            "description": entity.description,
                        },
                    )

                    tx.run(
                        """
                        MATCH (e:Entity {name: $name})
                        MATCH (d:Document {doc_id: $doc_id})
                        MERGE (d)-[:MENTIONS {chunk_id: $chunk_id}]->(e)
                        """,
                        {
                            "name": entity.name,
                            "doc_id": result.doc_id,
                            "chunk_id": result.chunk_id,
                        },
                    )

                for relation in result.relations:
                    relation_keys.add(
                        (
                            relation.source.name,
                            relation.relation,
                            relation.target.name,
                            relation.doc_id,
                        )
                    )
                    tx.run(
                        """
                        MATCH (s:Entity {name: $source})
                        MATCH (t:Entity {name: $target})
                        MERGE (s)-[r:RELATES_TO {type: $relation, doc_id: $doc_id}]->(t)
                        SET r.context = $context,
                            r.chunk_id = $chunk_id
                        """,
                        {
                            "source": relation.source.name,
                            "target": relation.target.name,
                            "relation": relation.relation,
                            "doc_id": relation.doc_id,
                            "context": relation.context,
                            "chunk_id": relation.chunk_id,
                        },
                    )

        with self.driver.session() as session:
            session.execute_write(_tx_run)

        duration_ms = int((time.perf_counter() - start) * 1000)
        return GraphUpsertStats(
            doc_id=doc_id,
            entities_upserted=len(entity_keys),
            relations_upserted=len(relation_keys),
            chunks_processed=len(results),
            duration_ms=duration_ms,
        )

    def get_entity(self, name: str) -> dict | None:
        lookup = self.lookup_entity(name)
        if lookup is None:
            return None
        return {
            "entity": lookup.entity.model_dump(),
            "relations": [relation.model_dump() for relation in lookup.direct_relations],
        }

    def lookup_entity(self, name: str) -> EntityLookupResult | None:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        try:
            entity_query, entity_params = CypherBuilder.entity_lookup(name)
            rel_query, rel_params = CypherBuilder.direct_relations(name, relation_types=None, limit=500)

            with self.driver.session() as session:
                entity_row = session.run(entity_query, entity_params).single()
                if entity_row is None:
                    return None

                rel_rows = session.run(rel_query, rel_params).data()

            entity_node = self._entity_node_from_neo4j(
                entity_row["e"],
                doc_count=int(entity_row.get("doc_count", 0)),
            )
            doc_ids = [doc_id for doc_id in entity_row.get("doc_ids", []) if doc_id]

            relations: list[RelationEdge] = []
            for row in rel_rows:
                e_node = row["e"]
                other_node = row["other"]
                rel = row["r"]
                start_name = str(e_node.get("name", ""))
                end_name = str(other_node.get("name", ""))
                rel_start_name = self._safe_node_name(getattr(rel, "start_node", None), start_name)
                if rel_start_name == entity_node.name:
                    source_name = entity_node.name
                    target_name = end_name
                else:
                    source_name = end_name
                    target_name = entity_node.name
                relations.append(self._relation_edge_from_rel(rel, source_name, target_name))

            return EntityLookupResult(
                entity=entity_node,
                direct_relations=relations,
                mentioned_in=doc_ids,
                total_relations=len(relations),
            )
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("lookup_entity failed", extra={"entity_name": name, "error": str(exc)})
            raise GraphQueryError("lookup_entity", str(exc)) from exc

    def traverse(self, request: GraphSearchRequest) -> TraversalResult:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        start = time.perf_counter()
        try:
            query, params = CypherBuilder.traversal(
                name=request.entity_name,
                hop_depth=int(request.hop_depth),
                relation_types=request.relation_types,
                entity_types=request.entity_types,
                limit=request.limit,
            )

            with self.driver.session() as session:
                rows = session.run(query, params).data()

            relation_filters = self._normalize_filter_values(request.relation_types)
            entity_type_filters = self._normalize_filter_values(request.entity_types)
            structural_rel_labels = {"RELATES_TO"}

            paths: list[GraphPath] = []
            nodes_by_name: dict[str, EntityNode] = {}
            edges_by_key: dict[tuple[str, str, str], RelationEdge] = {}

            for row in rows:
                row_nodes = row.get("path_nodes") or []
                row_rels = row.get("path_rels") or []

                path_nodes: list[EntityNode] = []
                path_edges: list[RelationEdge] = []

                for node in row_nodes:
                    node_name = str(node.get("name", ""))
                    if not node_name:
                        continue
                    node_type = str(node.get("entity_type", "OTHER"))
                    if entity_type_filters and node_type.upper() not in entity_type_filters:
                        continue
                    mapped = EntityNode(
                        name=node_name,
                        entity_type=node_type,
                        description=node.get("description"),
                        doc_count=0,
                    )
                    path_nodes.append(mapped)
                    if node_name not in nodes_by_name:
                        nodes_by_name[node_name] = mapped

                for idx, rel in enumerate(row_rels):
                    source_name = self._safe_node_name(getattr(rel, "start_node", None), "")
                    target_name = self._safe_node_name(getattr(rel, "end_node", None), "")

                    # Fallback for tuple-hydrated relationships where start/end nodes are not exposed.
                    if not source_name and idx < len(path_nodes):
                        source_name = path_nodes[idx].name
                    if not target_name and (idx + 1) < len(path_nodes):
                        target_name = path_nodes[idx + 1].name

                    edge = self._relation_edge_from_rel(rel, source_name, target_name)

                    if relation_filters:
                        # Support both structural relationship label filters (e.g. RELATES_TO)
                        # and semantic relation-property filters (e.g. WORKS_AT, FOUNDED_BY).
                        if relation_filters & structural_rel_labels:
                            pass
                        elif edge.relation.upper() not in relation_filters:
                            continue

                    path_edges.append(edge)
                    edge_key = self._edge_key(edge)
                    if edge_key not in edges_by_key:
                        edges_by_key[edge_key] = edge

                if path_edges or path_nodes:
                    paths.append(
                        GraphPath(
                            nodes=path_nodes,
                            edges=path_edges,
                            path_length=len(path_edges),
                            start_entity=request.entity_name,
                            end_entity=path_nodes[-1].name if path_nodes else None,
                        )
                    )

            traversal_ms = int((time.perf_counter() - start) * 1000)
            return TraversalResult(
                start_entity=request.entity_name,
                hop_depth=int(request.hop_depth),
                paths=paths,
                nodes=list(nodes_by_name.values()),
                edges=list(edges_by_key.values()),
                total_paths=len(paths),
                traversal_ms=traversal_ms,
            )
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("traverse failed", extra={"entity_name": request.entity_name, "error": str(exc)})
            raise GraphQueryError("traverse", str(exc)) from exc

    def find_connection(self, source: str, target: str, max_hops: int = 3) -> GraphPath | None:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        try:
            query, params = CypherBuilder.find_connection(source=source, target=target, max_hops=max_hops)
            with self.driver.session() as session:
                row = session.run(query, params).single()

            if row is None:
                return None

            nodes = [
                EntityNode(
                    name=str(node.get("name", "")),
                    entity_type=str(node.get("entity_type", "OTHER")),
                    description=node.get("description"),
                    doc_count=0,
                )
                for node in (row.get("path_nodes") or [])
            ]

            rels = row.get("path_rels") or []
            edges: list[RelationEdge] = []
            for idx, rel in enumerate(rels):
                source_name = self._safe_node_name(getattr(rel, "start_node", None), "")
                target_name = self._safe_node_name(getattr(rel, "end_node", None), "")
                if not source_name and idx < len(nodes):
                    source_name = nodes[idx].name
                if not target_name and (idx + 1) < len(nodes):
                    target_name = nodes[idx + 1].name
                edges.append(self._relation_edge_from_rel(rel, source_name, target_name))

            return GraphPath(
                nodes=nodes,
                edges=edges,
                path_length=len(edges),
                start_entity=source,
                end_entity=target,
            )
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("find_connection failed", extra={"source": source, "target": target, "error": str(exc)})
            raise GraphQueryError("find_connection", str(exc)) from exc

    def search_entities(self, partial_name: str, limit: int = 20) -> list[EntityNode]:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        try:
            query, params = CypherBuilder.entity_search(partial_name=partial_name, limit=limit)
            with self.driver.session() as session:
                rows = session.run(query, params).data()
            return [
                self._entity_node_from_neo4j(row["e"], doc_count=int(row.get("doc_count", 0)))
                for row in rows
            ]
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("search_entities failed", extra={"partial_name": partial_name, "error": str(exc)})
            raise GraphQueryError("search_entities", str(exc)) from exc

    def get_entities_by_type(self, entity_type: str, limit: int = 50) -> list[EntityNode]:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        try:
            query, params = CypherBuilder.entities_by_type(entity_type=entity_type, limit=limit)
            with self.driver.session() as session:
                rows = session.run(query, params).data()
            return [
                self._entity_node_from_neo4j(row["e"], doc_count=int(row.get("doc_count", 0)))
                for row in rows
            ]
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("get_entities_by_type failed", extra={"entity_type": entity_type, "error": str(exc)})
            raise GraphQueryError("get_entities_by_type", str(exc)) from exc

    def get_graph_stats(self) -> dict:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        try:
            query, params = CypherBuilder.graph_stats()
            with self.driver.session() as session:
                row = session.run(query, params).single()

            if row is None:
                return {"entity_count": 0, "doc_count": 0, "relation_count": 0}

            return {
                "entity_count": int(row.get("entity_count", 0)),
                "doc_count": int(row.get("doc_count", 0)),
                "relation_count": int(row.get("rel_count", 0)),
            }
        except GraphQueryError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("get_graph_stats failed", extra={"error": str(exc)})
            raise GraphQueryError("get_graph_stats", str(exc)) from exc

    def delete_document_graph(self, doc_id: str) -> int:
        if self.driver is None:
            raise RuntimeError("Neo4j driver is unavailable")

        with self.driver.session() as session:
            mentions_row = session.run(
                    """
                    MATCH (:Document {doc_id: $doc_id})-[m:MENTIONS]->(:Entity)
                    RETURN count(m) AS total
                    """,
                    {"doc_id": doc_id},
                ).single()
            mentions_count = int(mentions_row["total"] if mentions_row else 0)
            session.run(
                """
                MATCH (:Document {doc_id: $doc_id})-[m:MENTIONS]->(:Entity)
                DELETE m
                """,
                {"doc_id": doc_id},
            )

            relation_row = session.run(
                    """
                    MATCH ()-[r:RELATES_TO {doc_id: $doc_id}]->()
                    RETURN count(r) AS total
                    """,
                    {"doc_id": doc_id},
                ).single()
            relation_count = int(relation_row["total"] if relation_row else 0)
            session.run(
                """
                MATCH ()-[r:RELATES_TO {doc_id: $doc_id}]->()
                DELETE r
                """,
                {"doc_id": doc_id},
            )

            doc_row = session.run(
                    """
                    MATCH (d:Document {doc_id: $doc_id})
                    WITH collect(d) AS docs
                    FOREACH (x IN docs | DELETE x)
                    RETURN size(docs) AS total
                    """,
                    {"doc_id": doc_id},
                ).single()
            doc_count = int(doc_row["total"] if doc_row else 0)

            orphan_row = session.run(
                    """
                    MATCH (e:Entity)
                    WHERE NOT (e)--()
                    WITH collect(e) AS orphans
                    FOREACH (x IN orphans | DELETE x)
                    RETURN size(orphans) AS total
                    """
                ).single()
            orphan_count = int(orphan_row["total"] if orphan_row else 0)

        return mentions_count + relation_count + doc_count + orphan_count


_neo4j_store: Neo4jStore | None = None


def get_neo4j_store() -> Neo4jStore:
    global _neo4j_store
    if _neo4j_store is None:
        _neo4j_store = Neo4jStore()
    return _neo4j_store
