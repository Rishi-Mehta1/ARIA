from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.config import Settings, get_settings
from core.database import get_qdrant_client, init_qdrant_collections
from ingestion.chunker import DocumentChunk
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType, now_utc
from ingestion.registry import get_registry
from main import app
from rag.models import ChunkResult, SearchFilter, SemanticSearchRequest
from rag.searcher import SemanticSearcher
from rag.vector_store import get_vector_store


class _FakeEmbedder:
    def __init__(self, vector: list[float]):
        self._vector = vector

    def embed_query(self, query: str) -> list[float]:
        return self._vector


class _FakeVectorStore:
    def __init__(self, results: list[ChunkResult]):
        self._results = results

    def semantic_search(self, query_vector, top_k, score_threshold, filters):
        return self._results[:top_k]


def _set_valid_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
    monkeypatch.setenv("OPENROUTER_REASONING_ENABLED", "true")
    monkeypatch.setenv("QDRANT_HOST", "localhost")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    monkeypatch.setenv("QDRANT_COLLECTION_NAME", "aria_documents")
    monkeypatch.setenv("NEO4J_URI", "neo4j+s://example.databases.neo4j.io")
    monkeypatch.setenv("NEO4J_USER", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "pass")
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOCAL_TMP_PATH", str(tmp_path / "tmp"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def clear_registry() -> None:
    get_registry()._store.clear()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    _set_valid_env(monkeypatch, tmp_path)
    with TestClient(app) as sync_client:
        yield sync_client


@pytest.fixture
def integration_vector_store() -> Iterator:
    init_qdrant_collections()
    client = get_qdrant_client()
    if client is None:
        pytest.skip("Qdrant client is unavailable")
    try:
        client.get_collections()
    except Exception:  # noqa: BLE001
        pytest.skip("Qdrant is unreachable")

    store = get_vector_store()
    yield store


def _unit_results() -> list[ChunkResult]:
    return [
        ChunkResult(
            chunk_id="c1",
            doc_id="d1",
            text="alpha text",
            score=0.9,
            chunk_index=0,
            char_start=0,
            char_end=10,
            filename="f1.txt",
            doc_type="txt",
            source_url=None,
            page_count=None,
            metadata={},
        ),
        ChunkResult(
            chunk_id="c2",
            doc_id="d1",
            text="beta text",
            score=0.8,
            chunk_index=1,
            char_start=11,
            char_end=20,
            filename="f1.txt",
            doc_type="txt",
            source_url=None,
            page_count=None,
            metadata={},
        ),
        ChunkResult(
            chunk_id="c3",
            doc_id="d2",
            text="gamma text",
            score=0.7,
            chunk_index=2,
            char_start=21,
            char_end=30,
            filename="f2.txt",
            doc_type="txt",
            source_url=None,
            page_count=None,
            metadata={},
        ),
    ]


def _make_pairs(doc_id: str, doc_type: str, count: int) -> list[tuple[DocumentChunk, list[float]]]:
    now = datetime.now(timezone.utc)
    pairs: list[tuple[DocumentChunk, list[float]]] = []
    for i in range(count):
        chunk = DocumentChunk(
            chunk_id=f"{doc_id}_chunk_{i}",
            doc_id=doc_id,
            text=f"semantic text {doc_id} {i}",
            chunk_index=i,
            total_chunks=count,
            char_start=i * 25,
            char_end=i * 25 + 24,
            metadata={
                "filename": f"{doc_id}.txt",
                "doc_type": doc_type,
                "source_url": None,
                "page_count": None,
                "created_at": now.isoformat(),
            },
        )
        value = float(count - i)
        vector = [value] * 384
        pairs.append((chunk, vector))
    return pairs


@pytest.mark.integration
def test_search_returns_results(integration_vector_store) -> None:
    doc_id = f"sem_doc_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(doc_id)
    integration_vector_store.upsert_chunks(_make_pairs(doc_id, "txt", 3))

    searcher = SemanticSearcher(embedder=_FakeEmbedder([3.0] * 384), vector_store=integration_vector_store)
    response = searcher.search(SemanticSearchRequest(query="semantic text", top_k=5))

    assert response.total_returned >= 1


@pytest.mark.integration
def test_search_result_shape(integration_vector_store) -> None:
    doc_id = f"sem_shape_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(doc_id)
    integration_vector_store.upsert_chunks(_make_pairs(doc_id, "txt", 3))

    searcher = SemanticSearcher(embedder=_FakeEmbedder([3.0] * 384), vector_store=integration_vector_store)
    response = searcher.search(SemanticSearchRequest(query="semantic shape", top_k=3))

    assert response.results
    result = response.results[0]
    assert result.chunk_id
    assert result.doc_id
    assert result.text
    assert isinstance(result.score, float)
    assert result.filename is not None


@pytest.mark.integration
def test_scores_sorted_descending(integration_vector_store) -> None:
    doc_id = f"sem_sort_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(doc_id)
    integration_vector_store.upsert_chunks(_make_pairs(doc_id, "txt", 3))

    results = integration_vector_store.semantic_search(
        query_vector=[3.0] * 384,
        top_k=3,
        score_threshold=0.0,
        filters=SearchFilter(doc_ids=[doc_id]),
    )
    assert len(results) == 3
    assert results[0].score >= results[1].score >= results[2].score


@pytest.mark.integration
def test_score_threshold_filters_low_scores(integration_vector_store) -> None:
    doc_id = f"sem_threshold_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(doc_id)
    integration_vector_store.upsert_chunks(_make_pairs(doc_id, "txt", 4))

    base = integration_vector_store.semantic_search(
        query_vector=[4.0] * 384,
        top_k=4,
        score_threshold=0.0,
        filters=SearchFilter(doc_ids=[doc_id]),
    )
    filtered = integration_vector_store.semantic_search(
        query_vector=[4.0] * 384,
        top_k=4,
        score_threshold=0.99,
        filters=SearchFilter(doc_ids=[doc_id]),
    )

    assert len(base) >= len(filtered)


@pytest.mark.integration
def test_top_k_respected(integration_vector_store) -> None:
    doc_id = f"sem_topk_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(doc_id)
    integration_vector_store.upsert_chunks(_make_pairs(doc_id, "txt", 10))

    results = integration_vector_store.semantic_search(
        query_vector=[10.0] * 384,
        top_k=3,
        score_threshold=0.0,
        filters=SearchFilter(doc_ids=[doc_id]),
    )
    assert len(results) == 3


def test_top_k_exceeds_max_raises() -> None:
    searcher = SemanticSearcher(
        embedder=_FakeEmbedder([1.0] * 384),
        vector_store=_FakeVectorStore(_unit_results()),
    )

    with pytest.raises(ValueError, match="top_k must be between 1 and 20"):
        searcher.search(SemanticSearchRequest(query="hello", top_k=25))


def test_blank_query_raises() -> None:
    searcher = SemanticSearcher(
        embedder=_FakeEmbedder([1.0] * 384),
        vector_store=_FakeVectorStore(_unit_results()),
    )

    with pytest.raises(ValueError, match="non-empty"):
        searcher.search(SemanticSearchRequest(query="   ", top_k=5))


@pytest.mark.integration
def test_filter_by_doc_id(integration_vector_store) -> None:
    target_doc = f"sem_doc_a_{uuid4().hex[:8]}"
    other_doc = f"sem_doc_b_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(target_doc)
    integration_vector_store.delete_by_doc_id(other_doc)
    integration_vector_store.upsert_chunks(_make_pairs(target_doc, "txt", 3))
    integration_vector_store.upsert_chunks(_make_pairs(other_doc, "txt", 3))

    results = integration_vector_store.semantic_search(
        query_vector=[3.0] * 384,
        top_k=10,
        score_threshold=0.0,
        filters=SearchFilter(doc_ids=[target_doc]),
    )

    assert results
    assert all(result.doc_id == target_doc for result in results)


@pytest.mark.integration
def test_filter_by_doc_type(integration_vector_store) -> None:
    pdf_doc = f"sem_pdf_{uuid4().hex[:8]}"
    url_doc = f"sem_url_{uuid4().hex[:8]}"
    integration_vector_store.delete_by_doc_id(pdf_doc)
    integration_vector_store.delete_by_doc_id(url_doc)
    integration_vector_store.upsert_chunks(_make_pairs(pdf_doc, "pdf", 2))
    integration_vector_store.upsert_chunks(_make_pairs(url_doc, "url", 2))

    results = integration_vector_store.semantic_search(
        query_vector=[2.0] * 384,
        top_k=10,
        score_threshold=0.0,
        filters=SearchFilter(doc_types=["pdf"]),
    )

    assert results
    assert all(result.doc_type == "pdf" for result in results)


def test_search_by_doc_convenience() -> None:
    fake_results = _unit_results()
    searcher = SemanticSearcher(
        embedder=_FakeEmbedder([1.0] * 384),
        vector_store=_FakeVectorStore(fake_results),
    )

    first = searcher.search_by_doc(query="who is alpha", doc_id="d1", top_k=2)
    second = searcher.search(
        SemanticSearchRequest(
            query="who is alpha",
            top_k=2,
            filters=SearchFilter(doc_ids=["d1"]),
        )
    )

    assert [item.chunk_id for item in first.results] == [item.chunk_id for item in second.results]
    assert first.total_returned == second.total_returned


def test_unqueryable_doc_returns_400(client: TestClient) -> None:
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
            size_bytes=1,
            created_at=now,
            updated_at=now,
            metadata={},
        )
    )

    response = client.post(
        "/api/v1/query/semantic",
        json={
            "query": "test",
            "top_k": 3,
            "score_threshold": 0.0,
            "filters": {"doc_ids": [pending_doc]},
        },
    )

    assert response.status_code == 400
    assert pending_doc in response.json()["detail"]
