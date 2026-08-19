from __future__ import annotations

from datetime import datetime, timezone

import pytest
from qdrant_client.models import FieldCondition, Filter, MatchValue

from core.database import get_qdrant_client, init_qdrant_collections
from ingestion.chunker import DocumentChunk
from rag.vector_store import deterministic_uuid, get_vector_store


def _make_pairs(doc_id: str, count: int) -> list[tuple[DocumentChunk, list[float]]]:
    now = datetime.now(timezone.utc)
    pairs: list[tuple[DocumentChunk, list[float]]] = []
    for i in range(count):
        chunk = DocumentChunk(
            chunk_id=f"{doc_id}_chunk_{i}",
            doc_id=doc_id,
            text=f"chunk {i}",
            chunk_index=i,
            total_chunks=count,
            char_start=i * 10,
            char_end=i * 10 + 9,
            metadata={
                "doc_id": doc_id,
                "filename": "sample.txt",
                "doc_type": "txt",
                "chunk_index": i,
                "total_chunks": count,
                "char_start": i * 10,
                "char_end": i * 10 + 9,
                "source_url": None,
                "page_count": None,
                "created_at": now.isoformat(),
            },
        )
        vector = [float(i + 1)] * 384
        pairs.append((chunk, vector))
    return pairs


@pytest.fixture
def vector_store():
    init_qdrant_collections()
    client = get_qdrant_client()
    if client is None:
        pytest.skip("Qdrant is not available")
    return get_vector_store()


def _count_doc_points(vector_store, doc_id: str) -> int:
    doc_filter = Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])
    result = vector_store.client.count(
        collection_name=vector_store.collection_name,
        count_filter=doc_filter,
        exact=True,
    )
    return int(result.count)


def test_upsert_and_verify(vector_store) -> None:
    doc_id = "vs_doc_upsert"
    pairs = _make_pairs(doc_id, 3)

    vector_store.delete_by_doc_id(doc_id)
    result = vector_store.upsert_chunks(pairs)

    assert result.total_upserted == 3
    assert _count_doc_points(vector_store, doc_id) == 3


def test_deterministic_uuid_stable() -> None:
    chunk_id = "doc_stable_chunk_1"
    assert deterministic_uuid(chunk_id) == deterministic_uuid(chunk_id)


def test_upsert_idempotent(vector_store) -> None:
    doc_id = "vs_doc_idempotent"
    pairs = _make_pairs(doc_id, 3)

    vector_store.delete_by_doc_id(doc_id)
    vector_store.upsert_chunks(pairs)
    first_count = _count_doc_points(vector_store, doc_id)

    vector_store.upsert_chunks(pairs)
    second_count = _count_doc_points(vector_store, doc_id)

    assert first_count == second_count


def test_delete_by_doc_id(vector_store) -> None:
    doc_id = "vs_doc_delete"
    pairs = _make_pairs(doc_id, 2)

    vector_store.delete_by_doc_id(doc_id)
    vector_store.upsert_chunks(pairs)
    deleted = vector_store.delete_by_doc_id(doc_id)

    assert deleted >= 0
    assert _count_doc_points(vector_store, doc_id) == 0


def test_collection_stats_shape(vector_store) -> None:
    stats = vector_store.collection_stats()
    assert "total_vectors" in stats
    assert "collection_name" in stats
    assert "vector_size" in stats
