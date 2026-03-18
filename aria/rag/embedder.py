"""Embedding generation utilities for chunk and query vectors."""

from __future__ import annotations

import math
import time
from collections import deque

from pydantic import BaseModel

from core.llm import get_embeddings
from core.logger import get_logger
from ingestion.chunker import DocumentChunk

logger = get_logger(__name__)


class EmbeddingConfig(BaseModel):
    batch_size: int = 32
    show_progress: bool = False
    normalize: bool = True


class Embedder:
    def __init__(self, config: EmbeddingConfig = EmbeddingConfig()):
        self.config = config
        self._query_cache: dict[str, list[float]] = {}
        self._query_order: deque[str] = deque(maxlen=50)

    def _normalize_vector(self, vector: list[float]) -> list[float]:
        if not self.config.normalize:
            return vector

        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            return vector
        return [v / norm for v in vector]

    def embed_chunks(self, chunks: list[DocumentChunk]) -> list[tuple[DocumentChunk, list[float]]]:
        if not chunks:
            return []

        start = time.perf_counter()
        embeddings = get_embeddings()

        valid_entries: list[tuple[DocumentChunk, str]] = []
        for chunk in chunks:
            if not chunk.text or not chunk.text.strip():
                logger.warning("Skipping chunk with empty text", extra={"chunk_id": chunk.chunk_id})
                continue
            valid_entries.append((chunk, chunk.text))

        results: list[tuple[DocumentChunk, list[float]]] = []
        batch_size = max(1, self.config.batch_size)
        total = len(valid_entries)

        for start_idx in range(0, total, batch_size):
            batch = valid_entries[start_idx : start_idx + batch_size]
            batch_texts = [text for _, text in batch]
            batch_chunks = [chunk for chunk, _ in batch]
            try:
                vectors = embeddings.embed_documents(batch_texts)
            except Exception as exc:  # noqa: BLE001
                for chunk in batch_chunks:
                    logger.warning(
                        "Skipping chunk due to embedding batch failure",
                        extra={"chunk_id": chunk.chunk_id, "error": str(exc)},
                    )
                continue

            for chunk, vector in zip(batch_chunks, vectors):
                try:
                    normalized = self._normalize_vector([float(v) for v in vector])
                    results.append((chunk, normalized))
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Skipping chunk due to vector normalization failure",
                        extra={"chunk_id": chunk.chunk_id, "error": str(exc)},
                    )

        duration_ms = int((time.perf_counter() - start) * 1000)
        doc_id = chunks[0].doc_id if chunks else "unknown"
        batch_count = (total + batch_size - 1) // batch_size if total else 0
        logger.info(
            "Embedding completed",
            extra={
                "doc_id": doc_id,
                "total_chunks": total,
                "batch_count": batch_count,
                "embedding_ms": duration_ms,
            },
        )
        return results

    def _cache_set(self, query: str, vector: list[float]) -> None:
        if query in self._query_cache:
            try:
                self._query_order.remove(query)
            except ValueError:
                pass

        if len(self._query_order) == self._query_order.maxlen:
            oldest = self._query_order.popleft()
            self._query_cache.pop(oldest, None)

        self._query_order.append(query)
        self._query_cache[query] = vector

    def embed_query(self, query: str) -> list[float]:
        cached = self._query_cache.get(query)
        if cached is not None:
            return cached

        embeddings = get_embeddings()
        vector = embeddings.embed_query(query)
        normalized = self._normalize_vector([float(v) for v in vector])
        self._cache_set(query, normalized)
        return normalized


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder
