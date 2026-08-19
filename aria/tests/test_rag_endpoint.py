from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from api.routes import query as query_routes
from core.config import Settings, get_settings
from core.database import get_qdrant_client
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType, now_utc
from ingestion.registry import get_registry
from main import app
from rag.context_packer import Citation, PackedContext
from rag.generator import GeneratorResult
from rag.models import ChunkResult, CitedChunk, RAGContext


class FakeSearcher:
    def __init__(self, rag_context: RAGContext):
        self._rag_context = rag_context

    async def retrieve_and_rerank(self, request):
        _ = request
        return self._rag_context


class FakeGenerator:
    def __init__(self, answer: str = "Grounded answer from context.", reasoning: str | None = None):
        self._answer = answer
        self._reasoning = reasoning

    def generate(self, query, packed, config):
        _ = (query, packed, config)
        return GeneratorResult(
            answer=self._answer,
            reasoning=self._reasoning,
            model_used="openrouter/test-model",
            generate_ms=19,
            prompt_chars=420,
            answer_chars=len(self._answer),
            chunks_used=2,
        )


class FakeGeneratorNoSources(FakeGenerator):
    def generate(self, query, packed, config):
        _ = (query, packed, config)
        return GeneratorResult(
            answer="Answer without source footer.",
            reasoning=None,
            model_used="openrouter/test-model",
            generate_ms=22,
            prompt_chars=380,
            answer_chars=29,
            chunks_used=1,
        )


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
    monkeypatch.setenv("MAX_CONTEXT_CHARS", "6000")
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


def _build_chunk(idx: int) -> ChunkResult:
    return ChunkResult(
        chunk_id=f"chunk-{idx}",
        doc_id="doc-1",
        text=f"retrieved evidence block {idx}",
        score=0.95 - (idx * 0.05),
        chunk_index=idx,
        char_start=idx * 100,
        char_end=idx * 100 + 80,
        filename="evidence.txt",
        doc_type="txt",
        source_url=None,
        page_count=None,
        metadata={},
    )


def _build_mock_rag_context(strategy: str = "hybrid") -> RAGContext:
    chunk1 = _build_chunk(1)
    chunk2 = _build_chunk(2)

    cited_chunks = [
        Citation(
            citation_index=1,
            chunk_id=chunk1.chunk_id,
            doc_id=chunk1.doc_id,
            filename=chunk1.filename,
            source_url=chunk1.source_url,
            char_start=chunk1.char_start,
            char_end=chunk1.char_end,
            score=chunk1.score,
        ),
        Citation(
            citation_index=2,
            chunk_id=chunk2.chunk_id,
            doc_id=chunk2.doc_id,
            filename=chunk2.filename,
            source_url=chunk2.source_url,
            char_start=chunk2.char_start,
            char_end=chunk2.char_end,
            score=chunk2.score,
        ),
    ]

    packed = PackedContext(
        context_string="[1] Source: evidence.txt\nretrieved evidence block 1\n\n[2] Source: evidence.txt\nretrieved evidence block 2",
        cited_chunks=cited_chunks,
        citation_map={1: cited_chunks[0], 2: cited_chunks[1]},
        total_chars=180,
        chunks_included=2,
        chunks_dropped=0,
    )

    return RAGContext(
        query="What does the evidence say?",
        strategy=strategy,
        packed=packed,
        reranked_chunks=[chunk1, chunk2],
        sources=[
            CitedChunk(
                citation_index=1,
                chunk_id=chunk1.chunk_id,
                doc_id=chunk1.doc_id,
                filename=chunk1.filename,
                source_url=chunk1.source_url,
                char_start=chunk1.char_start,
                char_end=chunk1.char_end,
                score=chunk1.score,
            ),
            CitedChunk(
                citation_index=2,
                chunk_id=chunk2.chunk_id,
                doc_id=chunk2.doc_id,
                filename=chunk2.filename,
                source_url=chunk2.source_url,
                char_start=chunk2.char_start,
                char_end=chunk2.char_end,
                score=chunk2.score,
            ),
        ],
        citation_map={1: chunk1, 2: chunk2},
        retrieval_ms=31,
        rerank_ms=17,
        total_ms=60,
        backend_used="cohere",
        chunks_retrieved=8,
        chunks_after_rerank=2,
        chunks_in_context=2,
    )


def test_rag_returns_answer(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator())

    response = client.post(
        "/api/v1/query/rag",
        json={
            "query": "What does the evidence say?",
            "include_sources": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"].strip()


def test_rag_response_has_all_fields(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator(reasoning="trace"))

    response = client.post("/api/v1/query/rag", json={"query": "field check", "include_reasoning": True})
    assert response.status_code == 200

    body = response.json()
    expected_keys = {
        "query",
        "answer",
        "reasoning",
        "sources",
        "citation_map",
        "strategy",
        "retrieval_ms",
        "rerank_ms",
        "generate_ms",
        "total_ms",
        "llm_model",
        "embedding_model",
        "chunks_retrieved",
        "chunks_after_rerank",
        "chunks_in_context",
    }
    assert expected_keys.issubset(set(body.keys()))


def test_rag_sources_in_response_when_enabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator())

    response = client.post(
        "/api/v1/query/rag",
        json={"query": "sources on", "include_sources": True},
    )
    assert response.status_code == 200
    assert len(response.json()["sources"]) > 0


def test_rag_sources_empty_when_disabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGeneratorNoSources())

    response = client.post(
        "/api/v1/query/rag",
        json={"query": "sources off", "include_sources": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["sources"] == []
    assert body["citation_map"] == {}


def test_rag_filter_invalid_doc_returns_400(client: TestClient) -> None:
    pending_doc = str(uuid4())
    now = now_utc()
    get_registry().register(
        DocumentRecord(
            doc_id=pending_doc,
            filename="pending.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.PENDING,
            file_path="storage/pending.txt",
            source_url=None,
            size_bytes=10,
            created_at=now,
            updated_at=now,
            metadata={},
        )
    )

    response = client.post(
        "/api/v1/query/rag",
        json={
            "query": "invalid doc test",
            "filters": {"doc_ids": [pending_doc]},
        },
    )
    assert response.status_code == 400


def test_rag_blank_query_returns_422(client: TestClient) -> None:
    response = client.post("/api/v1/query/rag", json={"query": ""})
    assert response.status_code == 422


def test_timing_fields_present(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator())

    response = client.post("/api/v1/query/rag", json={"query": "timing check"})
    assert response.status_code == 200
    body = response.json()
    assert body["retrieval_ms"] > 0
    assert body["rerank_ms"] > 0
    assert body["generate_ms"] > 0
    assert body["total_ms"] > 0


def test_citation_map_matches_sources(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_routes, "get_searcher", lambda: FakeSearcher(_build_mock_rag_context()))
    monkeypatch.setattr(query_routes, "get_generator", lambda: FakeGenerator())

    response = client.post("/api/v1/query/rag", json={"query": "citation check", "include_sources": True})
    assert response.status_code == 200

    body = response.json()
    source_indexes = [source["citation_index"] for source in body["sources"]]
    citation_keys = [int(k) for k in body["citation_map"].keys()]
    assert sorted(source_indexes) == sorted(citation_keys)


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


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("OPENROUTER_API_KEY"), reason="OPENROUTER_API_KEY is required")
def test_full_rag_pipeline_end_to_end(client: TestClient) -> None:
    if not _qdrant_reachable():
        pytest.skip("Qdrant is unreachable")

    content = b"ARIA stores architecture notes about PostgreSQL failover and migration strategy."
    upload = client.post(
        "/api/v1/ingest/upload",
        files={"file": ("rag-e2e.txt", content, "text/plain")},
    )
    assert upload.status_code == 200
    doc_id = upload.json()["doc_id"]

    process = client.post(f"/api/v1/ingest/process/{doc_id}")
    assert process.status_code == 200

    status = _wait_for_status(client, doc_id)
    assert status["status"] == "completed"

    rag = client.post(
        "/api/v1/query/rag",
        json={
            "query": "What does this document say about PostgreSQL?",
            "filters": {"doc_ids": [doc_id]},
            "include_sources": True,
            "use_hybrid": True,
        },
    )
    assert rag.status_code == 200
    body = rag.json()
    assert body["answer"].strip()
    assert "postgresql" in body["answer"].lower()


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("OPENROUTER_API_KEY"), reason="OPENROUTER_API_KEY is required")
def test_rag_with_hybrid_vs_semantic(client: TestClient) -> None:
    if not _qdrant_reachable():
        pytest.skip("Qdrant is unreachable")

    content = b"Hybrid retrieval and semantic retrieval can both be used for ARIA question answering."
    upload = client.post(
        "/api/v1/ingest/upload",
        files={"file": ("rag-compare.txt", content, "text/plain")},
    )
    assert upload.status_code == 200
    doc_id = upload.json()["doc_id"]

    process = client.post(f"/api/v1/ingest/process/{doc_id}")
    assert process.status_code == 200

    status = _wait_for_status(client, doc_id)
    assert status["status"] == "completed"

    hybrid = client.post(
        "/api/v1/query/rag",
        json={
            "query": "How can ARIA retrieve information?",
            "filters": {"doc_ids": [doc_id]},
            "use_hybrid": True,
        },
    )
    semantic = client.post(
        "/api/v1/query/rag",
        json={
            "query": "How can ARIA retrieve information?",
            "filters": {"doc_ids": [doc_id]},
            "use_hybrid": False,
        },
    )

    assert hybrid.status_code == 200
    assert semantic.status_code == 200
    assert hybrid.json()["strategy"] == "hybrid"
    assert semantic.json()["strategy"] == "semantic"
    assert hybrid.json()["answer"].strip()
    assert semantic.json()["answer"].strip()


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("OPENROUTER_API_KEY"), reason="OPENROUTER_API_KEY is required")
def test_reasoning_field_populated_when_enabled(client: TestClient) -> None:
    if not _qdrant_reachable():
        pytest.skip("Qdrant is unreachable")

    content = b"Reasoning output test for ARIA with context evidence."
    upload = client.post(
        "/api/v1/ingest/upload",
        files={"file": ("rag-reasoning.txt", content, "text/plain")},
    )
    assert upload.status_code == 200
    doc_id = upload.json()["doc_id"]

    process = client.post(f"/api/v1/ingest/process/{doc_id}")
    assert process.status_code == 200

    status = _wait_for_status(client, doc_id)
    assert status["status"] == "completed"

    rag = client.post(
        "/api/v1/query/rag",
        json={
            "query": "Summarize the context.",
            "filters": {"doc_ids": [doc_id]},
            "include_reasoning": True,
        },
    )

    assert rag.status_code == 200
    reasoning = rag.json().get("reasoning")
    assert isinstance(reasoning, str)
    assert reasoning.strip()
