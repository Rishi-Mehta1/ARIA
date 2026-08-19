from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.routes import graph as graph_routes
from core.config import get_settings
from core.database import get_neo4j_driver
from graph.nl_translator import NLGraphTranslator, NLQueryIntent, NLTranslationResult
from graph.query_models import GraphPath, HopDepth, RelationEdge, TraversalResult
from main import app


class FakeLLM:
    def __init__(self, content: str):
        self.content = content

    def chat(self, messages, reasoning_enabled=False):
        _ = (messages, reasoning_enabled)
        return {"content": self.content}


class FakeStore:
    def __init__(self):
        self.calls: dict[str, Any] = {}
        self.lookup_map: dict[str, Any] = {}
        self.search_return = []

    def lookup_entity(self, name: str):
        self.calls.setdefault("lookup_entity", []).append(name)
        return self.lookup_map.get(name)

    def traverse(self, request):
        self.calls["traverse"] = request
        return TraversalResult(
            start_entity=request.entity_name,
            hop_depth=int(request.hop_depth),
            paths=[],
            nodes=[],
            edges=[],
            total_paths=0,
            traversal_ms=12,
        )

    def find_connection(self, source: str, target: str, max_hops: int = 3):
        self.calls["find_connection"] = (source, target, max_hops)
        return GraphPath(
            nodes=[],
            edges=[
                RelationEdge(
                    source=source,
                    target=target,
                    relation="RELATED_TO",
                    context=None,
                    doc_id="d1",
                    chunk_id="c1",
                )
            ],
            path_length=1,
            start_entity=source,
            end_entity=target,
        )

    def search_entities(self, partial_name: str, limit: int = 20):
        self.calls.setdefault("search_entities", []).append((partial_name, limit))
        return self.search_return

    def get_graph_stats(self):
        self.calls["get_graph_stats"] = True
        return {"entity_count": 10, "doc_count": 3, "relation_count": 18}


class FakeLookup:
    def __init__(self, name: str):
        self.entity = type("Entity", (), {"name": name})


class FakeEntityNode:
    def __init__(self, name: str, doc_count: int):
        self.name = name
        self.doc_count = doc_count


class FakeTranslatorForRoute:
    def execute(self, query: str, *, max_hops: int = 2, limit: int = 50):
        _ = (max_hops, limit)
        return NLTranslationResult(
            original_query=query,
            intent=NLQueryIntent(
                intent="entity_lookup",
                entities=["Rishi Mehta"],
                confidence=0.91,
                reasoning="single entity lookup",
            ),
            resolved_entities=["Rishi Mehta"],
            unresolved=[],
            cypher_used="MATCH (e:Entity {name: $name}) RETURN e",
            result={"entity": {"name": "Rishi Mehta"}},
            translation_ms=35,
            execution_ms=22,
        )


def _require_live_nl_integration() -> None:
    settings = get_settings()
    if "placeholder.databases.neo4j.io" in settings.NEO4J_URI:
        pytest.skip("NEO4J_URI is placeholder; skipping integration test")
    if not settings.OPENROUTER_API_KEY:
        pytest.skip("OPENROUTER_API_KEY is missing")

    driver = get_neo4j_driver()
    if driver is None:
        pytest.skip("Neo4j driver unavailable")
    try:
        driver.verify_connectivity()
    except Exception:  # noqa: BLE001
        pytest.skip("Neo4j not reachable")


def test_translate_entity_lookup_intent() -> None:
    llm = FakeLLM('{"intent":"entity_lookup","entities":["Elon Musk"],"hop_depth":1,"relation_types":null,"entity_types":null,"confidence":0.9,"reasoning":"single entity"}')
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=FakeStore())

    intent = translator.translate("Who is Elon Musk?")
    assert intent.intent == "entity_lookup"


def test_translate_find_connection_intent() -> None:
    llm = FakeLLM('{"intent":"find_connection","entities":["OpenAI","Microsoft"],"hop_depth":2,"relation_types":null,"entity_types":null,"confidence":0.92,"reasoning":"needs path"}')
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=FakeStore())

    intent = translator.translate("How are OpenAI and Microsoft connected?")
    assert intent.intent == "find_connection"
    assert len(intent.entities) == 2


def test_translate_traversal_hop_depth() -> None:
    llm = FakeLLM('{"intent":"traversal","entities":["Tesla"],"hop_depth":2,"relation_types":null,"entity_types":null,"confidence":0.8,"reasoning":"indirect"}')
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=FakeStore())

    intent = translator.translate("Show deep connections of Tesla")
    assert intent.hop_depth == 2


def test_translate_graph_stats_intent() -> None:
    llm = FakeLLM('{"intent":"graph_stats","entities":[],"hop_depth":1,"relation_types":null,"entity_types":null,"confidence":0.95,"reasoning":"stats"}')
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=FakeStore())

    intent = translator.translate("How many entities are in the graph?")
    assert intent.intent == "graph_stats"


def test_translate_parse_failure_fallback() -> None:
    llm = FakeLLM("not-json")
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=FakeStore())

    intent = translator.translate("anything")
    assert intent.intent == "entity_search"
    assert intent.confidence == 0.3


def test_disambiguate_exact_match() -> None:
    store = FakeStore()
    store.lookup_map["Elon Musk"] = FakeLookup("Elon Musk")
    translator = NLGraphTranslator(llm_client=FakeLLM("{}"), neo4j_store=store)

    resolved, unresolved = translator.disambiguate(["Elon Musk"])
    assert "Elon Musk" in resolved
    assert unresolved == []


def test_disambiguate_title_case_fallback() -> None:
    store = FakeStore()
    store.lookup_map["Elon Musk"] = FakeLookup("Elon Musk")
    translator = NLGraphTranslator(llm_client=FakeLLM("{}"), neo4j_store=store)

    resolved, unresolved = translator.disambiguate(["elon musk"])
    assert "Elon Musk" in resolved
    assert unresolved == []


def test_disambiguate_partial_search_single_result() -> None:
    store = FakeStore()
    store.search_return = [FakeEntityNode("OpenAI", 4)]
    translator = NLGraphTranslator(llm_client=FakeLLM("{}"), neo4j_store=store)

    resolved, unresolved = translator.disambiguate(["open"])
    assert resolved == ["OpenAI"]
    assert unresolved == []


def test_disambiguate_partial_search_multiple_uses_highest_doc_count() -> None:
    store = FakeStore()
    store.search_return = [
        FakeEntityNode("OpenAI Inc", 2),
        FakeEntityNode("OpenAI", 9),
        FakeEntityNode("OpenAI Labs", 3),
    ]
    translator = NLGraphTranslator(llm_client=FakeLLM("{}"), neo4j_store=store)

    resolved, unresolved = translator.disambiguate(["openai"])
    assert resolved == ["OpenAI"]
    assert unresolved == []


def test_disambiguate_no_match_goes_to_unresolved() -> None:
    store = FakeStore()
    store.search_return = []
    translator = NLGraphTranslator(llm_client=FakeLLM("{}"), neo4j_store=store)

    resolved, unresolved = translator.disambiguate(["doesnotexist"])
    assert resolved == []
    assert unresolved == ["doesnotexist"]


def test_execute_routes_to_traversal() -> None:
    llm = FakeLLM('{"intent":"traversal","entities":["Tesla"],"hop_depth":2,"relation_types":null,"entity_types":null,"confidence":0.8,"reasoning":"traverse"}')
    store = FakeStore()
    store.lookup_map["Tesla"] = FakeLookup("Tesla")
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=store)

    _ = translator.execute("Show Tesla connections")
    assert "traverse" in store.calls


def test_execute_routes_to_find_connection() -> None:
    llm = FakeLLM('{"intent":"find_connection","entities":["OpenAI","Microsoft"],"hop_depth":2,"relation_types":null,"entity_types":null,"confidence":0.9,"reasoning":"path"}')
    store = FakeStore()
    store.lookup_map["OpenAI"] = FakeLookup("OpenAI")
    store.lookup_map["Microsoft"] = FakeLookup("Microsoft")
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=store)

    _ = translator.execute("How are OpenAI and Microsoft connected?")
    assert "find_connection" in store.calls


def test_execute_find_connection_missing_entity_returns_partial() -> None:
    llm = FakeLLM('{"intent":"find_connection","entities":["OpenAI","MissingOne"],"hop_depth":2,"relation_types":null,"entity_types":null,"confidence":0.9,"reasoning":"path"}')
    store = FakeStore()
    store.lookup_map["OpenAI"] = FakeLookup("OpenAI")
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=store)

    result = translator.execute("How are OpenAI and MissingOne connected?")
    assert isinstance(result.result, dict)
    assert "Insufficient resolved entities" in result.result["message"]


def test_execute_graph_stats() -> None:
    llm = FakeLLM('{"intent":"graph_stats","entities":[],"hop_depth":1,"relation_types":null,"entity_types":null,"confidence":0.8,"reasoning":"stats"}')
    store = FakeStore()
    translator = NLGraphTranslator(llm_client=llm, neo4j_store=store)

    _ = translator.execute("How many entities?")
    assert store.calls.get("get_graph_stats") is True


@pytest.mark.integration
def test_nl_query_entity_lookup_end_to_end() -> None:
    _require_live_nl_integration()
    translator = NLGraphTranslator()

    output = translator.execute("Tell me about Rishi Mehta")
    assert output.intent.intent in {"entity_lookup", "entity_search"}
    assert output.result is not None


@pytest.mark.integration
def test_nl_query_traversal_end_to_end() -> None:
    _require_live_nl_integration()
    translator = NLGraphTranslator()

    output = translator.execute("What is Rishi Mehta connected to?")
    assert output.intent.intent in {"traversal", "entity_lookup", "entity_search"}


@pytest.mark.integration
def test_nl_query_endpoint_get(monkeypatch: pytest.MonkeyPatch) -> None:
    _require_live_nl_integration()
    monkeypatch.setattr(graph_routes, "get_nl_translator", lambda: FakeTranslatorForRoute())

    with TestClient(app) as client:
        response = client.get("/api/v1/graph/nl-query?q=Who+is+Rishi+Mehta")

    assert response.status_code == 200
    assert "intent" in response.json()


@pytest.mark.integration
def test_nl_query_endpoint_post(monkeypatch: pytest.MonkeyPatch) -> None:
    _require_live_nl_integration()
    monkeypatch.setattr(graph_routes, "get_nl_translator", lambda: FakeTranslatorForRoute())

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/graph/nl-query",
            json={"query": "Tell me about Rishi Mehta", "max_hops": 2, "limit": 50},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["original_query"]
    assert "result" in body


@pytest.mark.integration
def test_disambiguation_resolves_lowercase() -> None:
    _require_live_nl_integration()
    translator = NLGraphTranslator()

    resolved, unresolved = translator.disambiguate(["rishi mehta"])
    assert "Rishi Mehta" in resolved
    assert unresolved == []
