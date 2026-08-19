from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from ingestion.chunker import DocumentChunk
from rag.embedder import Embedder, EmbeddingConfig


class FakeEmbeddings:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        vectors = []
        for idx, _ in enumerate(texts):
            base = float(idx + 1)
            vectors.append([base] * 384)
        return vectors

    def embed_query(self, query: str) -> list[float]:
        return [1.0] * 384


def _make_chunks(count: int) -> list[DocumentChunk]:
    now = datetime.now(timezone.utc)
    chunks: list[DocumentChunk] = []
    for i in range(count):
        chunks.append(
            DocumentChunk(
                chunk_id=f"doc1_chunk_{i}",
                doc_id="doc1",
                text=f"chunk text {i}",
                chunk_index=i,
                total_chunks=count,
                char_start=i * 10,
                char_end=i * 10 + 9,
                metadata={
                    "doc_id": "doc1",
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
        )
    return chunks


def test_embed_chunks_returns_correct_count(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    chunks = _make_chunks(5)
    result = Embedder().embed_chunks(chunks)

    assert len(result) == 5


def test_vector_dimension(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    chunks = _make_chunks(3)
    result = Embedder().embed_chunks(chunks)

    assert all(len(vector) == 384 for _, vector in result)


def test_l2_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    chunks = _make_chunks(2)
    embedder = Embedder(EmbeddingConfig(normalize=True))
    result = embedder.embed_chunks(chunks)

    for _, vector in result:
        norm = math.sqrt(sum(v * v for v in vector))
        assert abs(norm - 1.0) <= 1e-5


def test_embed_query_returns_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    vector = Embedder().embed_query("what is aria")
    assert isinstance(vector, list)
    assert len(vector) == 384


def test_batch_size_respected(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    chunks = _make_chunks(10)
    embedder = Embedder(EmbeddingConfig(batch_size=4))
    embedder.embed_chunks(chunks)

    assert len(fake.calls) == 3


def test_bad_chunk_skipped(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    fake = FakeEmbeddings()
    monkeypatch.setattr("rag.embedder.get_embeddings", lambda: fake)

    chunks = _make_chunks(3)
    chunks[1].text = ""
    result = Embedder().embed_chunks(chunks)

    assert len(result) == 2
    assert any("Skipping chunk with empty text" in rec.message for rec in caplog.records)
