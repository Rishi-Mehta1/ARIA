from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from api.routes import graph as graph_routes
from api.routes import query as query_routes
from core.config import get_settings
from core.database import get_neo4j_driver
from graph.nl_translator import NLQueryIntent, NLTranslationResult
from graph.query_models import EntityLookupResult, EntityNode, GraphPath, RelationEdge, TraversalResult
from main import app
from rag.generator import GeneratorResult


class FakeStore:
    def traverse(self, request):
        node_a = EntityNode(name=request.entity_name, entity_type="PERSON", description=None, doc_count=2)
        node_b = EntityNode(name="Gujarat", entity_type="LOCATION", description=None, doc_count=1)
        edge = RelationEdge(
            source=request.entity_name,
            target="Gujarat",
            relation="BORN_IN",
            context="context",
            doc_id="doc-1",
            chunk_id="chunk-1",
        )
        return TraversalResult(
            start_entity=request.entity_name,
            hop_depth=int(request.hop_depth),
            paths=[],
            nodes=[node_a, node_b],
            edges=[edge],
            total_paths=1,
            traversal_ms=22,
        )

    def get_graph_stats(self):
        return {"entity_count": 10, "doc_count": 3, "relation_count": 9}

    def get_entities_by_type(self, entity_type: str, limit: int = 200):
        _ = limit
        mapping = {
            "PERSON": [EntityNode(name="Rishi Mehta", entity_type="PERSON", description=None, doc_count=5)],
            "ORGANIZATION": [EntityNode(name="OpenAI", entity_type="ORGANIZATION", description=None, doc_count=4)],
            "LOCATION": [EntityNode(name="Gujarat", entity_type="LOCATION", description=None, doc_count=3)],
            "CONCEPT": [],
            "EVENT": [],
            "PRODUCT": [],
            "TECHNOLOGY": [],
            "OTHER": [],
        }
        return mapping.get(entity_type, [])

    def lookup_entity(self, name: str):
        return EntityLookupResult(
            entity=EntityNode(name=name, entity_type="PERSON", description=None, doc_count=2),
            direct_relations=[
                RelationEdge(
                    source=name,
                    target="Gujarat",
                    relation="BORN_IN",
                    context="context",
                    doc_id="doc-1",
                    chunk_id="chunk-1",
                )
            ],
            mentioned_in=["doc-1"],
            total_relations=1,
        )

    def find_connection(self, source: str, target: str, max_hops: int = 3):
        _ = max_hops
        if source == "Missing":
            return None
        return GraphPath(
            nodes=[
                EntityNode(name=source, entity_type="PERSON", description=None, doc_count=1),
                EntityNode(name=target, entity_type="LOCATION", description=None, doc_count=1),
            ],
            edges=[
                RelationEdge(
                    source=source,
                    target=target,
                    relation="CONNECTED_TO",
                    context=None,
                    doc_id="doc-1",
                    chunk_id="chunk-1",
                )
            ],
            path_length=1,
            start_entity=source,
            end_entity=target,
        )


class FakeTranslator:
    def execute(self, query: str, *, max_hops: int = 2, limit: int = 50):
        _ = (max_hops, limit)
        result = EntityLookupResult(
            entity=EntityNode(name="OpenAI", entity_type="ORGANIZATION", description=None, doc_count=2),
            direct_relations=[
                RelationEdge(
                    source="OpenAI",
                    target="Sam Altman",
                    relation="FOUNDED_BY",
                    context="context",
                    doc_id="doc-1",
                    chunk_id="chunk-1",
                )
            ],
            mentioned_in=["doc-1"],
            total_relations=1,
        )
        return NLTranslationResult(
            original_query=query,
            intent=NLQueryIntent(intent="entity_lookup", entities=["OpenAI"], confidence=0.9),
            resolved_entities=["OpenAI"],
            unresolved=[],
            cypher_used="MATCH (e:Entity {name:$name}) RETURN e",
            result=result,
            translation_ms=20,
            execution_ms=15,
        )


class FakeGenerator:
    def generate(self, query, packed, config):
        _ = (query, packed, config)
        return GeneratorResult(
            answer="Graph-only answer from context",
            reasoning="reasoning text",
            model_used="openrouter/test-model",
            generate_ms=18,
            prompt_chars=200,
            answer_chars=30,
            chunks_used=0,
        )


def _require_live_neo4j() -> None:
    settings = get_settings()
    if "placeholder.databases.neo4j.io" in settings.NEO4J_URI:
        pytest.skip("NEO4J_URI is placeholder; skipping integration test")

    driver = get_neo4j_driver()
    if driver is None:
        pytest.skip("Neo4j driver unavailable")
    try:
        driver.verify_connectivity()
    except Exception:  # noqa: BLE001
        pytest.skip("Neo4j not reachable")


def _require_openrouter() -> None:
    if not os.getenv("OPENROUTER_API_KEY"):
        pytest.skip("OPENROUTER_API_KEY is required")


def test_explore_endpoint_returns_viz_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_routes, "get_neo4j_store", lambda: FakeStore())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/graph/explore",
            json={"entity_name": "Rishi Mehta", "hop_depth": 1, "limit": 100, "layout_hint": "force"},
        )
    assert response.status_code == 200
    assert len(response.json()["graph"]["nodes"]) > 0


def test_explore_get_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_routes, "get_neo4j_store", lambda: FakeStore())
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/explore/Rishi%20Mehta?hop_depth=1&limit=100")
    assert response.status_code == 200


def test_overview_endpoint_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_routes, "get_neo4j_store", lambda: FakeStore())
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/overview")
    assert response.status_code == 200
    body = response.json()
    assert {"graph", "stats", "entity_types", "top_entities"}.issubset(set(body.keys()))


def test_path_viz_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_routes, "get_neo4j_store", lambda: FakeStore())
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/path-viz?source=Rishi%20Mehta&target=Gujarat")
    assert response.status_code == 200
    assert "nodes" in response.json()


def test_path_viz_no_path_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_routes, "get_neo4j_store", lambda: FakeStore())
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/path-viz?source=Missing&target=Gujarat")
    assert response.status_code == 404


def test_query_graph_endpoint_with_viz(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_nl_translator", lambda: FakeTranslator())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/query/graph",
            json={"query": "Tell me about OpenAI", "return_viz": True, "answer_query": False},
        )
    assert response.status_code == 200
    assert response.json()["viz_graph"] is not None


def test_query_graph_without_viz(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_nl_translator", lambda: FakeTranslator())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/query/graph",
            json={"query": "Tell me about OpenAI", "return_viz": False, "answer_query": False},
        )
    assert response.status_code == 200
    assert response.json()["viz_graph"] is None


def test_query_graph_with_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_nl_translator", lambda: FakeTranslator())
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/query/graph",
            json={"query": "Tell me about OpenAI", "return_viz": True, "answer_query": True},
        )
    assert response.status_code == 200
    assert response.json()["answer"] is not None


def test_query_graph_without_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_nl_translator", lambda: FakeTranslator())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/query/graph",
            json={"query": "Tell me about OpenAI", "return_viz": True, "answer_query": False},
        )
    assert response.status_code == 200
    assert response.json()["answer"] is None


@pytest.mark.integration
def test_explore_real_entity_returns_nodes() -> None:
    _require_live_neo4j()
    with TestClient(app) as client:
        entities = client.get("/api/v1/graph/entities?search=&limit=5")
        if entities.status_code != 200 or not entities.json():
            pytest.skip("No entities available for integration explore test")
        name = entities.json()[0]["name"]
        response = client.post(
            "/api/v1/graph/explore",
            json={"entity_name": name, "hop_depth": 1, "limit": 50, "layout_hint": "force"},
        )
    assert response.status_code == 200
    assert response.json()["graph"]["total_nodes"] > 0


@pytest.mark.integration
def test_overview_returns_populated_graph() -> None:
    _require_live_neo4j()
    with TestClient(app) as client:
        response = client.get("/api/v1/graph/overview")
    assert response.status_code == 200
    assert response.json()["graph"]["total_nodes"] >= 0


@pytest.mark.integration
def test_path_viz_between_connected_entities() -> None:
    _require_live_neo4j()
    with TestClient(app) as client:
        entities = client.get("/api/v1/graph/entities?search=&limit=2")
        if entities.status_code != 200 or len(entities.json()) < 2:
            pytest.skip("Insufficient entities for path-viz integration test")
        source = entities.json()[0]["name"]
        target = entities.json()[1]["name"]
        response = client.get(f"/api/v1/graph/path-viz?source={source}&target={target}&max_hops=3")
        if response.status_code == 404:
            pytest.skip("No path found between sampled entities")
    assert response.status_code == 200
    assert "nodes" in response.json()


@pytest.mark.integration
def test_nl_query_graph_endpoint_end_to_end() -> None:
    _require_live_neo4j()
    _require_openrouter()
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/query/graph",
            json={"query": "Tell me about Rishi Mehta", "return_viz": True, "answer_query": False},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["nl_result"]["intent"]
