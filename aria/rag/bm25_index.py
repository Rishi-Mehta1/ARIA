"""In-memory BM25 index over ingested chunks for hybrid retrieval."""

from __future__ import annotations

import re
from collections.abc import Iterable

from rank_bm25 import BM25Okapi

from core.config import get_settings
from core.database import get_qdrant_client
from core.logger import get_logger
from ingestion.chunker import DocumentChunk
from rag.models import SearchFilter

logger = get_logger(__name__)


class BM25Index:
    def __init__(self) -> None:
        self._chunks_by_id: dict[str, DocumentChunk] = {}
        self._corpus: list[DocumentChunk] = []
        self._tokenized_corpus: list[list[str]] = []
        self._bm25: BM25Okapi | None = None

    @staticmethod
    def simple_tokenize(text: str) -> list[str]:
        normalized = re.sub(r"[^a-z0-9\s]", " ", text.lower())
        return [token for token in normalized.split() if len(token) >= 2]

    def _rebuild(self) -> None:
        self._corpus = list(self._chunks_by_id.values())
        self._tokenized_corpus = [self.simple_tokenize(chunk.text) for chunk in self._corpus]

        if not self._tokenized_corpus:
            self._bm25 = None
        else:
            self._bm25 = BM25Okapi(self._tokenized_corpus)

    def add_chunks(self, chunks: list[DocumentChunk]) -> None:
        added = 0
        for chunk in chunks:
            if chunk.chunk_id in self._chunks_by_id:
                continue
            self._chunks_by_id[chunk.chunk_id] = chunk
            added += 1

        if added > 0:
            self._rebuild()

        logger.info(
            "BM25 index updated",
            extra={
                "added_chunks": added,
                "total_indexed_chunks": len(self._corpus),
            },
        )

    def remove_by_doc_id(self, doc_id: str) -> int:
        to_remove = [chunk_id for chunk_id, chunk in self._chunks_by_id.items() if chunk.doc_id == doc_id]
        for chunk_id in to_remove:
            self._chunks_by_id.pop(chunk_id, None)

        removed = len(to_remove)
        if removed > 0:
            self._rebuild()

        logger.info(
            "BM25 index document removal",
            extra={
                "doc_id": doc_id,
                "removed_chunks": removed,
                "total_indexed_chunks": len(self._corpus),
            },
        )
        return removed

    def _matches_filters(self, chunk: DocumentChunk, filters: SearchFilter) -> bool:
        if filters.doc_ids and chunk.doc_id not in set(filters.doc_ids):
            return False

        doc_type = str(chunk.metadata.get("doc_type") or "")
        if filters.doc_types and doc_type not in set(filters.doc_types):
            return False

        if filters.filename:
            filename = str(chunk.metadata.get("filename") or "").lower()
            if filters.filename.lower() not in filename:
                return False

        return True

    def search(self, query: str, top_k: int, filters: SearchFilter) -> list[tuple[DocumentChunk, float]]:
        if self._bm25 is None or not self._corpus:
            return []

        query_tokens = self.simple_tokenize(query)
        if not query_tokens:
            return []

        raw_scores: Iterable[float] = self._bm25.get_scores(query_tokens)
        scored_pairs: list[tuple[DocumentChunk, float]] = []

        for chunk, score in zip(self._corpus, raw_scores):
            numeric_score = float(score)
            if not self._matches_filters(chunk, filters):
                continue
            scored_pairs.append((chunk, numeric_score))

        if not scored_pairs:
            return []

        max_score = max(score for _, score in scored_pairs)
        if max_score <= 0:
            return []

        normalized = [(chunk, score / max_score) for chunk, score in scored_pairs]
        normalized.sort(key=lambda item: item[1], reverse=True)
        return normalized[:top_k]

    def corpus_size(self) -> int:
        return len(self._corpus)

    def recover_from_qdrant(self) -> int:
        client = get_qdrant_client()
        if client is None:
            return 0

        recovered_chunks: list[DocumentChunk] = []
        offset = None

        try:
            collection_name = get_settings().QDRANT_COLLECTION_NAME

            while True:
                points, offset = client.scroll(
                    collection_name=collection_name,
                    limit=256,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )

                for point in points:
                    payload = point.payload or {}
                    chunk_id = payload.get("chunk_id")
                    doc_id = payload.get("doc_id")
                    text = payload.get("text")
                    if not chunk_id or not doc_id or not isinstance(text, str):
                        continue

                    chunk_index = payload.get("chunk_index")
                    char_start = payload.get("char_start")
                    char_end = payload.get("char_end")

                    metadata = {
                        key: value
                        for key, value in payload.items()
                        if key
                        not in {
                            "chunk_id",
                            "doc_id",
                            "text",
                            "chunk_index",
                            "char_start",
                            "char_end",
                        }
                    }

                    recovered_chunks.append(
                        DocumentChunk(
                            chunk_id=str(chunk_id),
                            doc_id=str(doc_id),
                            text=text,
                            chunk_index=int(chunk_index) if chunk_index is not None else 0,
                            total_chunks=int(payload.get("total_chunks") or 0),
                            char_start=int(char_start) if char_start is not None else 0,
                            char_end=int(char_end) if char_end is not None else 0,
                            metadata=metadata,
                        )
                    )

                if offset is None:
                    break

            before = self.corpus_size()
            self.add_chunks(recovered_chunks)
            return max(0, self.corpus_size() - before)
        except Exception as exc:  # noqa: BLE001
            logger.warning("BM25 recovery from Qdrant failed", extra={"error": str(exc)})
            return 0


_bm25_index: BM25Index | None = None


def get_bm25_index() -> BM25Index:
    global _bm25_index
    if _bm25_index is None:
        _bm25_index = BM25Index()
    return _bm25_index
