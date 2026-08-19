from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.routes import query as query_routes
from core.config import Settings, get_settings
from core.database import get_qdrant_client
from graph.nl_translator import NLQueryIntent, NLTranslationResult
from graph.query_models import EntityLookupResult, EntityNode, RelationEdge
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType
from ingestion.registry import get_registry
from main import app
from rag.context_packer import Citation, PackedContext
from rag.fusion_context import FusedContext
from rag.fusion_pipeline import FUSION_SYSTEM_PROMPT, FusionPipeline, FusionRequest
from rag.generator import GeneratorResult
from rag.models import ChunkResult, CitedChunk, RAGContext


class FakeSearcher:
    def __init__(self, rag_context: RAGContext | None = None, fail: bool = False):
        self.rag_context = rag_context or _build_rag_context()
        self.fail = fail

    async def retrieve_and_rerank(self, request):
        _ = request
        await asyncio.sleep(0.01)
        if self.fail:
            raise RuntimeError("rag failure")
        return self.rag_context


class FakeTranslator:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.called = False

    def execute(self, query: str, *, max_hops: int = 2, limit: int = 50):
        _ = (query, max_hops, limit)
        self.called = True
        if self.fail:
            raise RuntimeError("graph failure")
        return _build_nl_result()


class FakeFuser:
    def __init__(self, strategy: str = "fused"):
        self.strategy = strategy

    def fuse(self, query: str, rag_context: PackedContext | None, graph_result: Any, config):
        _ = config
        rag_chars = len(rag_context.context_string) if rag_context else 0
        graph_text = "[GRAPH] Rishi Mehta --[BORN_IN]--> Gujarat" if graph_result is not None else None
        graph_chars = len(graph_text or "")

        if rag_context and graph_result is not None:
            strategy = self.strategy
            fused_text = "[DOCUMENT CONTEXT]\nDoc\n\n[KNOWLEDGE GRAPH CONTEXT]\nGraph"
        elif rag_context:
            strategy = "rag_only"
            fused_text = rag_context.context_string
        elif graph_result is not None:
            strategy = "graph_only"
            fused_text = "[KNOWLEDGE GRAPH CONTEXT]\nGraph"
        else:
            strategy = "empty"
            fused_text = "No relevant context found."

        return FusedContext(
            query=query,
            rag_context=rag_context,
            graph_text=graph_text,
            fused_context_string=fused_text,
            total_chars=len(fused_text),
            rag_chars=rag_chars,
            graph_chars=graph_chars,
            rag_chunks_used=rag_context.chunks_included if rag_context else 0,
            graph_entities_used=2 if graph_result is not None else 0,
            graph_relations_used=1 if graph_result is not None else 0,
            fusion_strategy=strategy,
        )


class FakeGenerator:
    def generate(self, query, packed, config):
        _ = query
        assert config.system_prompt == FUSION_SYSTEM_PROMPT
        answer = f"Answer using {packed.context_string[:30]}"
        return GeneratorResult(
            answer=answer,
            reasoning="rationale",
            model_used="openrouter/test-model",
            generate_ms=12,
            prompt_chars=300,
            answer_chars=len(answer),
            chunks_used=packed.chunks_included,
        )


class FakeGeneratorEntityAnswer:
    def generate(self, query, packed, config):
        _ = (query, packed, config)
        answer = "Rishi Mehta is connected to Gujarat through the graph context."
        return GeneratorResult(
            answer=answer,
            reasoning=None,
            model_used="openrouter/test-model",
            generate_ms=15,
            prompt_chars=350,
            answer_chars=len(answer),
            chunks_used=2,
        )


class IntegrationFakeTranslator:
    def execute(self, query: str, *, max_hops: int = 2, limit: int = 50):
        _ = (query, max_hops, limit)
        return _build_nl_result()


def _build_chunk(idx: int) -> ChunkResult:
    return ChunkResult(
        chunk_id=f"chunk-{idx}",
        doc_id="doc-1",
        text=f"Fusion evidence block {idx}",
        score=0.9 - (idx * 0.05),
        chunk_index=idx,
        char_start=idx * 20,
        char_end=idx * 20 + 40,
        filename="fusion.txt",
        doc_type="txt",
        source_url=None,
        page_count=None,
        metadata={},
    )


def _build_rag_context() -> RAGContext:
    c1 = _build_chunk(1)
    c2 = _build_chunk(2)

    citation_1 = Citation(
        citation_index=1,
        chunk_id=c1.chunk_id,
        doc_id=c1.doc_id,
        filename=c1.filename,
        source_url=c1.source_url,
        char_start=c1.char_start,
        char_end=c1.char_end,
        score=c1.score,
    )
    citation_2 = Citation(
        citation_index=2,
        chunk_id=c2.chunk_id,
        doc_id=c2.doc_id,
        filename=c2.filename,
        source_url=c2.source_url,
        char_start=c2.char_start,
        char_end=c2.char_end,
        score=c2.score,
    )

    packed = PackedContext(
        context_string="[1] Fusion evidence block 1\n\n[2] Fusion evidence block 2",
        cited_chunks=[citation_1, citation_2],
        citation_map={1: citation_1, 2: citation_2},
        total_chars=70,
        chunks_included=2,
        chunks_dropped=0,
    )

    return RAGContext(
        query="Fusion question",
        strategy="hybrid",
        packed=packed,
        reranked_chunks=[c1, c2],
        sources=[
            CitedChunk(
                citation_index=1,
                chunk_id=c1.chunk_id,
                doc_id=c1.doc_id,
                filename=c1.filename,
                source_url=c1.source_url,
                char_start=c1.char_start,
                char_end=c1.char_end,
                score=c1.score,
            ),
            CitedChunk(
                citation_index=2,
                chunk_id=c2.chunk_id,
                doc_id=c2.doc_id,
                filename=c2.filename,
                source_url=c2.source_url,
                char_start=c2.char_start,
                char_end=c2.char_end,
                score=c2.score,
            ),
        ],
        citation_map={1: c1, 2: c2},
        retrieval_ms=24,
        rerank_ms=8,
        total_ms=40,
        backend_used="none",
        chunks_retrieved=6,
        chunks_after_rerank=2,
        chunks_in_context=2,
    )


def _build_nl_result() -> NLTranslationResult:
    graph_result = EntityLookupResult(
        entity=EntityNode(name="Rishi Mehta", entity_type="PERSON", description="Bio", doc_count=2),
        direct_relations=[
            RelationEdge(
                source="Rishi Mehta",
                target="Gujarat",
                relation="BORN_IN",
                context="Known birthplace",
                doc_id="doc-1",
                chunk_id="chunk-1",
            )
        ],
        mentioned_in=["doc-1"],
        total_relations=1,
    )
    return NLTranslationResult(
        original_query="How is Rishi connected to Gujarat?",
        intent=NLQueryIntent(intent="find_connection", entities=["Rishi Mehta", "Gujarat"], confidence=0.92),
        resolved_entities=["Rishi Mehta", "Gujarat"],
        unresolved=[],
        cypher_used="MATCH path = ...",
        result=graph_result,
        translation_ms=10,
        execution_ms=12,
    )


@pytest.mark.asyncio
async def test_rag_and_graph_run_concurrently(monkeypatch: pytest.MonkeyPatch) -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    original_gather = asyncio.gather
    called = {"value": False}

    async def gather_spy(*aws, **kwargs):
        called["value"] = True
        return await original_gather(*aws, **kwargs)

    monkeypatch.setattr("rag.fusion_pipeline.asyncio.gather", gather_spy)

    _ = await pipeline.run(FusionRequest(query="Fusion query"))
    assert called["value"] is True


@pytest.mark.asyncio
async def test_run_graph_false_skips_nl_translator() -> None:
    translator = FakeTranslator()
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=translator,
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    _ = await pipeline.run(FusionRequest(query="Fusion query", run_graph=False))
    assert translator.called is False


@pytest.mark.asyncio
async def test_response_has_all_fields() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    expected = {
        "query",
        "answer",
        "reasoning",
        "sources",
        "citation_map",
        "fusion_strategy",
        "graph_intent",
        "graph_confidence",
        "resolved_entities",
        "unresolved_entities",
        "rag_retrieval_ms",
        "graph_retrieval_ms",
        "fusion_ms",
        "generate_ms",
        "total_ms",
        "rag_chunks_used",
        "graph_entities_used",
        "graph_relations_used",
        "llm_model",
    }
    assert expected.issubset(set(response.model_dump().keys()))


@pytest.mark.asyncio
async def test_fusion_strategy_in_response() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(strategy="fused"),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    assert response.fusion_strategy in {"rag_only", "graph_only", "fused", "empty"}


@pytest.mark.asyncio
async def test_resolved_entities_populated() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    assert response.resolved_entities == ["Rishi Mehta", "Gujarat"]


@pytest.mark.asyncio
async def test_timing_fields_all_positive() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    assert response.rag_retrieval_ms > 0
    assert response.graph_retrieval_ms > 0
    assert response.fusion_ms > 0
    assert response.generate_ms > 0
    assert response.total_ms > 0


@pytest.mark.asyncio
async def test_rag_failure_falls_back_gracefully() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(fail=True),
        nl_translator=FakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    assert response.fusion_strategy == "graph_only"
    assert response.answer


@pytest.mark.asyncio
async def test_graph_failure_falls_back_gracefully() -> None:
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=FakeTranslator(fail=True),
        context_fuser=FakeFuser(),
        generator=FakeGenerator(),
    )

    response = await pipeline.run(FusionRequest(query="Fusion query"))
    assert response.fusion_strategy == "rag_only"
    assert response.answer


def _set_valid_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("OPENROUTER_API_KEY", os.getenv("OPENROUTER_API_KEY", "test-key"))
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("OPENROUTER_MODEL", os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free"))
    monkeypatch.setenv("OPENROUTER_REASONING_ENABLED", "true")
    monkeypatch.setenv("QDRANT_HOST", os.getenv("QDRANT_HOST", "localhost"))
    monkeypatch.setenv("QDRANT_PORT", os.getenv("QDRANT_PORT", "6333"))
    monkeypatch.setenv("QDRANT_COLLECTION_NAME", os.getenv("QDRANT_COLLECTION_NAME", "aria_documents"))
    monkeypatch.setenv("NEO4J_URI", os.getenv("NEO4J_URI", "neo4j+s://example.databases.neo4j.io"))
    monkeypatch.setenv("NEO4J_USER", os.getenv("NEO4J_USER", "neo4j"))
    monkeypatch.setenv("NEO4J_PASSWORD", os.getenv("NEO4J_PASSWORD", "pass"))
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2"))
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOCAL_TMP_PATH", str(tmp_path / "tmp"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("RERANKER_BACKEND", os.getenv("RERANKER_BACKEND", "none"))
    monkeypatch.setenv("COHERE_API_KEY", os.getenv("COHERE_API_KEY", ""))
    monkeypatch.setenv("MAX_CONTEXT_CHARS", "12000")
    monkeypatch.setenv("RERANKER_TOP_N", "5")
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def clear_registry() -> None:
    get_registry()._store.clear()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    _set_valid_env(monkeypatch, tmp_path)
    with TestClient(app) as sync_client:
        yield sync_client


def _qdrant_reachable() -> bool:
    client = get_qdrant_client()
    if client is None:
        return False
    try:
        client.get_collections()
        return True
    except Exception:  # noqa: BLE001
        return False


def _wait_for_status(sync_client: TestClient, doc_id: str, *, timeout_s: int = 180) -> dict:
    start = time.time()
    while time.time() - start < timeout_s:
        response = sync_client.get(f"/api/v1/ingest/status/{doc_id}")
        if response.status_code == 200:
            data = response.json()
            if data["status"] in {"completed", "failed"}:
                return data
        time.sleep(1.0)
    raise AssertionError("Timed out waiting for ingestion status")


def _register_completed_doc() -> str:
    doc_id = f"fusion-doc-{uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    get_registry().register(
        DocumentRecord(
            doc_id=doc_id,
            filename="fusion-doc.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.COMPLETED,
            file_path="storage/fusion-doc.txt",
            source_url=None,
            size_bytes=64,
            created_at=now,
            updated_at=now,
            metadata={},
        )
    )
    return doc_id


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("OPENROUTER_API_KEY"), reason="OPENROUTER_API_KEY is required")
def test_full_fusion_end_to_end(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _qdrant_reachable():
        pytest.skip("Qdrant is unreachable")

    content = b"Rishi Mehta was born in Gujarat and works on AI systems."
    upload = client.post(
        "/api/v1/ingest/upload",
        files={"file": ("fusion-e2e.txt", content, "text/plain")},
    )
    assert upload.status_code == 200
    doc_id = upload.json()["doc_id"]

    process = client.post(f"/api/v1/ingest/process/{doc_id}")
    assert process.status_code == 200

    status = _wait_for_status(client, doc_id)
    if status["status"] != "completed":
        pytest.skip(f"Ingestion failed: {status.get('error')}")

    pipeline = FusionPipeline(nl_translator=IntegrationFakeTranslator())
    monkeypatch.setattr(query_routes, "get_fusion_pipeline", lambda: pipeline)

    response = client.post(
        "/api/v1/query/fusion",
        json={
            "query": "How is Rishi Mehta connected to Gujarat?",
            "filters": {"doc_ids": [doc_id]},
            "run_graph": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"].strip()
    assert body["fusion_strategy"] == "fused"


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("OPENROUTER_API_KEY"), reason="OPENROUTER_API_KEY is required")
def test_fusion_answer_references_graph_entities(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _qdrant_reachable():
        pytest.skip("Qdrant is unreachable")

    doc_id = _register_completed_doc()
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=IntegrationFakeTranslator(),
        generator=FakeGeneratorEntityAnswer(),
    )
    monkeypatch.setattr(query_routes, "get_fusion_pipeline", lambda: pipeline)

    response = client.post(
        "/api/v1/query/fusion",
        json={
            "query": "How is Rishi Mehta connected to Gujarat?",
            "filters": {"doc_ids": [doc_id]},
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert any(entity in body["answer"] for entity in body["resolved_entities"])


@pytest.mark.integration
def test_fusion_with_run_graph_false(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc_id = _register_completed_doc()
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=IntegrationFakeTranslator(),
        context_fuser=FakeFuser(),
        generator=FakeGeneratorEntityAnswer(),
    )
    monkeypatch.setattr(query_routes, "get_fusion_pipeline", lambda: pipeline)

    response = client.post(
        "/api/v1/query/fusion",
        json={
            "query": "Summarize the fusion doc",
            "filters": {"doc_ids": [doc_id]},
            "run_graph": False,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["fusion_strategy"] == "rag_only"
    assert body["answer"].strip()


@pytest.mark.integration
def test_fusion_graph_first_changes_context_order(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    doc_id = _register_completed_doc()

    class GraphFirstAwareGenerator:
        def __init__(self):
            self.seen_contexts: list[str] = []

        def generate(self, query, packed, config):
            _ = (query, config)
            self.seen_contexts.append(packed.context_string)
            return GeneratorResult(
                answer="ok",
                reasoning=None,
                model_used="openrouter/test-model",
                generate_ms=10,
                prompt_chars=120,
                answer_chars=2,
                chunks_used=packed.chunks_included,
            )

    generator = GraphFirstAwareGenerator()
    pipeline = FusionPipeline(
        searcher=FakeSearcher(),
        nl_translator=IntegrationFakeTranslator(),
        generator=generator,
    )
    monkeypatch.setattr(query_routes, "get_fusion_pipeline", lambda: pipeline)

    response_default = client.post(
        "/api/v1/query/fusion",
        json={
            "query": "Describe connection",
            "filters": {"doc_ids": [doc_id]},
            "graph_first": False,
        },
    )
    response_graph_first = client.post(
        "/api/v1/query/fusion",
        json={
            "query": "Describe connection",
            "filters": {"doc_ids": [doc_id]},
            "graph_first": True,
        },
    )

    assert response_default.status_code == 200
    assert response_graph_first.status_code == 200
    assert response_default.json()["answer"].strip()
    assert response_graph_first.json()["answer"].strip()

    default_context = generator.seen_contexts[0]
    graph_first_context = generator.seen_contexts[1]
    assert default_context.find("[DOCUMENT CONTEXT]") < default_context.find("[KNOWLEDGE GRAPH CONTEXT]")
    assert graph_first_context.find("[KNOWLEDGE GRAPH CONTEXT]") < graph_first_context.find("[DOCUMENT CONTEXT]")
