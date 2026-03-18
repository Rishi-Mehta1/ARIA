"""Recursive text chunking for extracted documents."""

from __future__ import annotations

import time

from pydantic import BaseModel, Field

from core.logger import get_logger
from ingestion.extractors import ExtractedDocument
from ingestion.models import DocumentRecord

logger = get_logger(__name__)


class ChunkConfig(BaseModel):
    chunk_size: int = 512
    chunk_overlap: int = 64
    min_chunk_size: int = 50
    separators: list[str] = Field(default_factory=lambda: ["\n\n", "\n", ". ", " ", ""])


class DocumentChunk(BaseModel):
    chunk_id: str
    doc_id: str
    text: str
    chunk_index: int
    total_chunks: int
    char_start: int
    char_end: int
    metadata: dict


class RecursiveChunker:
    def __init__(self) -> None:
        pass

    def _split_recursive(self, text: str, separators: list[str], chunk_size: int) -> list[str]:
        if len(text) <= chunk_size:
            return [text]
        if not separators:
            return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]

        sep = separators[0]
        if sep == "":
            return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]

        pieces = text.split(sep)
        if len(pieces) == 1:
            return self._split_recursive(text, separators[1:], chunk_size)

        results: list[str] = []
        for index, piece in enumerate(pieces):
            segment = piece
            if index < len(pieces) - 1:
                segment += sep
            if len(segment) <= chunk_size:
                results.append(segment)
            else:
                results.extend(self._split_recursive(segment, separators[1:], chunk_size))
        return results

    def _merge_segments(self, segments: list[str], chunk_size: int) -> list[str]:
        merged: list[str] = []
        current = ""
        for segment in segments:
            if not current:
                current = segment
                continue

            if len(current) + len(segment) <= chunk_size:
                current += segment
            else:
                merged.append(current)
                current = segment

        if current:
            merged.append(current)
        return merged

    def chunk(
        self,
        extracted: ExtractedDocument,
        doc_record: DocumentRecord,
        config: ChunkConfig,
    ) -> list[DocumentChunk]:
        start = time.perf_counter()
        raw_text = extracted.raw_text or ""
        if not raw_text.strip():
            return []

        segments = self._split_recursive(raw_text, config.separators, config.chunk_size)
        base_chunks = self._merge_segments(segments, config.chunk_size)

        offsets: list[tuple[int, int]] = []
        cursor = 0
        for chunk_text in base_chunks:
            if not chunk_text:
                continue
            start_pos = raw_text.find(chunk_text, cursor)
            if start_pos == -1:
                start_pos = cursor
            end_pos = min(len(raw_text), start_pos + len(chunk_text))
            offsets.append((start_pos, end_pos))
            cursor = end_pos

        results: list[DocumentChunk] = []
        for idx, (start_pos, end_pos) in enumerate(offsets):
            overlap_start = start_pos if idx == 0 else max(0, offsets[idx - 1][1] - config.chunk_overlap)
            chunk_text = raw_text[overlap_start:end_pos]

            if len(chunk_text.strip()) < config.min_chunk_size:
                continue

            metadata = {
                "doc_id": doc_record.doc_id,
                "filename": doc_record.filename,
                "doc_type": doc_record.doc_type.value,
                "chunk_index": len(results),
                "total_chunks": 0,
                "char_start": overlap_start,
                "char_end": end_pos,
                "source_url": doc_record.source_url,
                "page_count": extracted.page_count,
                **(doc_record.metadata or {}),
                **(extracted.metadata or {}),
            }

            results.append(
                DocumentChunk(
                    chunk_id=f"{doc_record.doc_id}_chunk_{len(results)}",
                    doc_id=doc_record.doc_id,
                    text=chunk_text,
                    chunk_index=len(results),
                    total_chunks=0,
                    char_start=overlap_start,
                    char_end=end_pos,
                    metadata=metadata,
                )
            )

        total = len(results)
        for chunk in results:
            chunk.total_chunks = total
            chunk.metadata["total_chunks"] = total
            chunk.metadata["chunk_index"] = chunk.chunk_index

        duration_ms = int((time.perf_counter() - start) * 1000)
        avg_size = int(sum(len(chunk.text) for chunk in results) / total) if total else 0
        logger.info(
            "Chunking completed",
            extra={
                "doc_id": doc_record.doc_id,
                "total_chunks": total,
                "avg_chunk_size_chars": avg_size,
                "chunking_ms": duration_ms,
            },
        )

        return results
