from __future__ import annotations

from datetime import datetime, timezone

from ingestion.chunker import ChunkConfig, RecursiveChunker
from ingestion.extractors import ExtractedDocument
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType


def _make_doc_record() -> DocumentRecord:
    now = datetime.now(timezone.utc)
    return DocumentRecord(
        doc_id="doc123",
        filename="sample.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.PENDING,
        file_path="C:/tmp/doc123/sample.txt",
        source_url=None,
        size_bytes=1000,
        created_at=now,
        updated_at=now,
        metadata={"source": "unit-test"},
    )


def _make_extracted(text: str) -> ExtractedDocument:
    return ExtractedDocument(
        doc_id="doc123",
        raw_text=text,
        page_count=None,
        metadata={"title": "Test"},
        extraction_ms=10,
    )


def test_chunk_count_correct() -> None:
    text = "A" * 1300
    chunker = RecursiveChunker()
    config = ChunkConfig(chunk_size=512, chunk_overlap=64, min_chunk_size=50)

    chunks = chunker.chunk(_make_extracted(text), _make_doc_record(), config)

    assert len(chunks) >= 3


def test_overlap_applied() -> None:
    text = "".join(chr((i % 26) + 65) for i in range(1200))
    overlap = 64
    chunker = RecursiveChunker()
    config = ChunkConfig(chunk_size=300, chunk_overlap=overlap, min_chunk_size=50)

    chunks = chunker.chunk(_make_extracted(text), _make_doc_record(), config)

    assert len(chunks) >= 2
    for i in range(len(chunks) - 1):
        assert chunks[i].text[-overlap:] == chunks[i + 1].text[:overlap]


def test_min_chunk_size_filter() -> None:
    text = ("Large chunk text. " * 30) + "x"
    chunker = RecursiveChunker()
    config = ChunkConfig(chunk_size=200, chunk_overlap=20, min_chunk_size=50)

    chunks = chunker.chunk(_make_extracted(text), _make_doc_record(), config)

    assert all(len(chunk.text.strip()) >= 50 for chunk in chunks)


def test_metadata_inherited() -> None:
    text = "metadata test " * 80
    chunker = RecursiveChunker()
    config = ChunkConfig(chunk_size=256, chunk_overlap=32, min_chunk_size=50)

    chunks = chunker.chunk(_make_extracted(text), _make_doc_record(), config)

    assert chunks
    for chunk in chunks:
        assert chunk.metadata["doc_id"] == "doc123"
        assert chunk.metadata["filename"] == "sample.txt"
        assert chunk.metadata["doc_type"] == "txt"


def test_chunk_ids_unique() -> None:
    text = "unique id text " * 120
    chunker = RecursiveChunker()
    config = ChunkConfig(chunk_size=256, chunk_overlap=32, min_chunk_size=50)

    chunks = chunker.chunk(_make_extracted(text), _make_doc_record(), config)
    chunk_ids = [chunk.chunk_id for chunk in chunks]

    assert len(chunk_ids) == len(set(chunk_ids))
