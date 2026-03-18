"""Parameterized Cypher query builder for graph-query operations."""

from __future__ import annotations


class CypherBuilder:
    @staticmethod
    def entity_lookup(name: str) -> tuple[str, dict]:
        query = """
        MATCH (e:Entity {name: $name})
        OPTIONAL MATCH (d:Document)-[:MENTIONS]->(e)
        RETURN e, collect(DISTINCT d.doc_id) AS doc_ids,
               count(DISTINCT d) AS doc_count
        """
        return query, {"name": name}

    @staticmethod
    def direct_relations(name: str, relation_types: list[str] | None, limit: int = 200) -> tuple[str, dict]:
        query = """
        MATCH (e:Entity {name: $name})-[r:RELATES_TO]-(other:Entity)
        WHERE $relation_types IS NULL OR r.type IN $relation_types
        RETURN e, r, other
        LIMIT $limit
        """
        return query, {
            "name": name,
            "relation_types": relation_types,
            "limit": limit,
        }

    @staticmethod
    def traversal(
        name: str,
        hop_depth: int,
        relation_types: list[str] | None,
        entity_types: list[str] | None,
        limit: int,
    ) -> tuple[str, dict]:
        depth = max(1, min(int(hop_depth), 3))
        query = f"""
        MATCH path = (start:Entity {{name: $name}})-[:RELATES_TO*1..{depth}]-(end:Entity)
        WHERE $entity_types IS NULL OR ANY(
            n IN nodes(path) WHERE toUpper(coalesce(n.entity_type, '')) IN [t IN $entity_types | toUpper(t)]
        )
        RETURN nodes(path) AS path_nodes, relationships(path) AS path_rels
        LIMIT $limit
        """
        return query, {
            "name": name,
            "depth": depth,
            "relation_types": relation_types,
            "entity_types": entity_types,
            "limit": limit,
        }

    @staticmethod
    def find_connection(source: str, target: str, max_hops: int = 3) -> tuple[str, dict]:
                depth = max(1, min(int(max_hops), 5))
                query = f"""
        MATCH path = shortestPath(
                    (a:Entity {{name: $source}})-[:RELATES_TO*1..{depth}]-(b:Entity {{name: $target}})
        )
                RETURN nodes(path) AS path_nodes, relationships(path) AS path_rels
                """
                return query, {"source": source, "target": target}

    @staticmethod
    def entities_by_type(entity_type: str, limit: int = 50) -> tuple[str, dict]:
        query = """
        MATCH (e:Entity {entity_type: $entity_type})
        OPTIONAL MATCH (d:Document)-[:MENTIONS]->(e)
        RETURN e, count(DISTINCT d) AS doc_count
        ORDER BY doc_count DESC
        LIMIT $limit
        """
        return query, {"entity_type": entity_type, "limit": limit}

    @staticmethod
    def entity_search(partial_name: str, limit: int = 20) -> tuple[str, dict]:
        query = """
        MATCH (e:Entity)
        WHERE toLower(e.name) CONTAINS toLower($partial_name)
        OPTIONAL MATCH (d:Document)-[:MENTIONS]->(e)
        RETURN e, count(DISTINCT d) AS doc_count
        ORDER BY doc_count DESC, e.name ASC
        LIMIT $limit
        """
        return query, {"partial_name": partial_name, "limit": limit}

    @staticmethod
    def graph_stats() -> tuple[str, dict]:
        query = """
        MATCH (e:Entity)
        WITH count(e) AS entity_count
        MATCH (d:Document)
        WITH entity_count, count(d) AS doc_count
        MATCH ()-[r:RELATES_TO]->()
        WITH entity_count, doc_count, count(r) AS rel_count
        RETURN entity_count, doc_count, rel_count
        """
        return query, {}
