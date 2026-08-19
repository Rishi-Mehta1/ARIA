from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.database import get_neo4j_driver
from graph.cypher_builder import CypherBuilder
from graph.models import Entity, EntityType, ExtractionResult, Relation
from graph.neo4j_store import Neo4jStore, get_neo4j_store
from graph.query_models import GraphSearchRequest, HopDepth
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType
from main import app


class _FakeResult:
    def __init__(self, single_value=None, data_value=None):
        self._single_value = single_value
        self._data_value = data_value or []

    def single(self):
        return self._single_value

    def data(self):
        return self._data_value


class _FakeSession:
    def __init__(self, responses):
        self._responses = responses
        self._idx = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def run(self, query, params=None):
        _ = (query, params)
        response = self._responses[self._idx]
        self._idx += 1
        return response


class _FakeDriver:
    def __init__(self, responses):
        self._responses = responses

    def session(self):
        return _FakeSession(self._responses)


def _require_live_neo4j() -> None:
    if "placeholder.databases.neo4j.io" in get_settings().NEO4J_URI:
        pytest.skip("NEO4J_URI is placeholder; skipping integration test")

    driver = get_neo4j_driver()
    if driver is None:
        pytest.skip("Neo4j driver is unavailable")
    try:
        driver.verify_connectivity()
    except Exception:  # noqa: BLE001
        pytest.skip("Neo4j is unreachable")


def _seed_graph_fixture(store: Neo4jStore) -> dict[str, str]:
    suffix = uuid4().hex[:8]
    doc_id = f"graph-doc-{suffix}"

    now = datetime.now(timezone.utc)
    doc_record = DocumentRecord(
        doc_id=doc_id,
        filename=f"graph-{suffix}.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.COMPLETED,
        file_path=None,
        source_url=None,
        size_bytes=256,
        created_at=now,
        updated_at=now,
        metadata={},
    )
    store.upsert_document_node(doc_record)

    alpha = Entity(name=f"Alpha-{suffix}", entity_type=EntityType.CONCEPT, description="alpha desc")
    beta = Entity(name=f"Beta-{suffix}", entity_type=EntityType.CONCEPT, description="beta desc")
    gamma = Entity(name=f"Gamma-{suffix}", entity_type=EntityType.CONCEPT, description="gamma desc")
    delta = Entity(name=f"Delta-{suffix}", entity_type=EntityType.OTHER, description="delta desc")

    chunk1 = ExtractionResult(
        doc_id=doc_id,
        chunk_id=f"{doc_id}-c1",
        entities=[alpha, beta],
        relations=[
            Relation(
                source=alpha,
                relation="RELATED_TO",
                target=beta,
                context="alpha relates to beta",
                chunk_id=f"{doc_id}-c1",
                doc_id=doc_id,
                confidence=0.9,
            )
        ],
        extraction_ms=10,
        llm_model="test-model",
    )
    chunk2 = ExtractionResult(
        doc_id=doc_id,
        chunk_id=f"{doc_id}-c2",
        entities=[beta, gamma],
        relations=[
            Relation(
                source=beta,
                relation="RELATED_TO",
                target=gamma,
                context="beta relates to gamma",
                chunk_id=f"{doc_id}-c2",
                doc_id=doc_id,
                confidence=0.9,
            )
        ],
        extraction_ms=12,
        llm_model="test-model",
    )
    chunk3 = ExtractionResult(
        doc_id=doc_id,
        chunk_id=f"{doc_id}-c3",
        entities=[delta],
        relations=[],
        extraction_ms=8,
        llm_model="test-model",
    )

    store.upsert_entities_and_relations([chunk1, chunk2, chunk3])
    return {
        "doc_id": doc_id,
        "alpha": alpha.name,
        "beta": beta.name,
        "gamma": gamma.name,
        "delta": delta.name,
    }


def test_cypher_builder_entity_lookup_parameterized() -> None:
    query, params = CypherBuilder.entity_lookup("OpenAI")
    assert "$name" in query
    assert "OpenAI" not in query
    assert params["name"] == "OpenAI"


def test_cypher_builder_traversal_depth_1() -> None:
    query, _ = CypherBuilder.traversal("A", hop_depth=1, relation_types=None, entity_types=None, limit=50)
    assert "*1..1" in query


def test_cypher_builder_traversal_depth_3() -> None:
    query, _ = CypherBuilder.traversal("A", hop_depth=3, relation_types=None, entity_types=None, limit=50)
    assert "*1..3" in query


def test_cypher_builder_traversal_entity_filter_uses_any() -> None:
    query, _ = CypherBuilder.traversal("A", hop_depth=2, relation_types=None, entity_types=["PERSON"], limit=50)
    assert "ANY(" in query
    assert "nodes(path) AS path_nodes" in query


def test_cypher_builder_find_connection_uses_shortest_path() -> None:
    query, params = CypherBuilder.find_connection("A", "B", max_hops=3)
    assert "shortestPath" in query
    assert "*1..3" in query
    assert "$max_hops" not in query
    assert params == {"source": "A", "target": "B"}


def test_cypher_builder_find_connection_clamps_hops() -> None:
    query, _ = CypherBuilder.find_connection("A", "B", max_hops=99)
    assert "*1..5" in query


def test_entity_search_partial_name() -> None:
    query, _ = CypherBuilder.entity_search("alp", limit=20)
    assert "CONTAINS" in query


def test_lookup_returns_none_for_missing() -> None:
    store = Neo4jStore()
    store.driver = _FakeDriver(responses=[_FakeResult(single_value=None)])
    assert store.lookup_entity("missing-entity") is None


def test_lookup_handles_tuple_relationship_shape() -> None:
    store = Neo4jStore()
    entity_row = {
        "e": {"name": "Rishi Mehta", "entity_type": "PERSON", "description": "desc"},
        "doc_ids": ["doc-1"],
        "doc_count": 1,
    }
    relation_row = {
        "e": {"name": "Rishi Mehta"},
        "other": {"name": "OpenAI"},
        "r": ("FOUNDED", {"context": "context text", "doc_id": "doc-1", "chunk_id": "c-1"}),
    }
    store.driver = _FakeDriver(
        responses=[
            _FakeResult(single_value=entity_row),
            _FakeResult(data_value=[relation_row]),
        ]
    )

    result = store.lookup_entity("Rishi Mehta")
    assert result is not None
    assert result.total_relations == 1
    assert result.direct_relations[0].relation == "FOUNDED"


def test_normalize_filter_values_uppercases() -> None:
    normalized = Neo4jStore._normalize_filter_values([" person ", "organization"])
    assert normalized == {"PERSON", "ORGANIZATION"}


@pytest.mark.integration
def test_lookup_entity_exists() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    result = store.lookup_entity(fixture["alpha"])
    assert result is not None
    assert result.entity.name == fixture["alpha"]
    assert result.total_relations >= 1


@pytest.mark.integration
def test_lookup_entity_missing_returns_none() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    result = store.lookup_entity("XYZNONEXISTENT")
    assert result is None


@pytest.mark.integration
def test_traverse_one_hop() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    result = store.traverse(
        GraphSearchRequest(entity_name=fixture["alpha"], hop_depth=HopDepth.ONE, limit=50)
    )
    assert result.total_paths > 0
    assert all(path.path_length <= 1 for path in result.paths)


@pytest.mark.integration
def test_traverse_two_hop_more_paths_than_one() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    one_hop = store.traverse(
        GraphSearchRequest(entity_name=fixture["alpha"], hop_depth=HopDepth.ONE, limit=50)
    )
    two_hop = store.traverse(
        GraphSearchRequest(entity_name=fixture["alpha"], hop_depth=HopDepth.TWO, limit=50)
    )
    assert two_hop.total_paths >= one_hop.total_paths


@pytest.mark.integration
def test_find_connection_returns_path() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    path = store.find_connection(fixture["alpha"], fixture["gamma"], max_hops=3)
    assert path is not None
    assert path.path_length > 0


@pytest.mark.integration
def test_find_connection_unreachable_returns_none() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    path = store.find_connection(fixture["alpha"], fixture["delta"], max_hops=2)
    assert path is None


@pytest.mark.integration
def test_search_entities_partial_match() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    partial = fixture["alpha"].split("-")[0]
    items = store.search_entities(partial, limit=20)
    assert any(item.name == fixture["alpha"] for item in items)


@pytest.mark.integration
def test_graph_stats_nonzero_after_ingestion() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    _seed_graph_fixture(store)

    stats = store.get_graph_stats()
    assert stats["entity_count"] > 0
    assert stats["doc_count"] > 0
    assert stats["relation_count"] > 0


@pytest.mark.integration
def test_graph_endpoint_entity_404() -> None:
    _require_live_neo4j()
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/entity/NONEXISTENT")
        assert response.status_code == 404


@pytest.mark.integration
def test_graph_search_endpoint() -> None:
    _require_live_neo4j()
    store = get_neo4j_store()
    fixture = _seed_graph_fixture(store)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/graph/search",
            json={
                "entity_name": fixture["alpha"],
                "hop_depth": 2,
                "limit": 20,
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert "query" in body
    assert "result" in body
    assert "cypher_used" in body
    assert body["result"]["total_paths"] >= 1
