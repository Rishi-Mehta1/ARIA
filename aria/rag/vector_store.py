"""Qdrant vector store adapter for chunk upsert and retrieval operations."""

from __future__ import annotations

import time
import uuid
from math import sqrt

from pydantic import BaseModel
from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchAny,
    MatchText,
    MatchValue,
    PointStruct,
)

from core.config import get_settings
from core.database import get_qdrant_client
from core.logger import get_logger
from ingestion.chunker import DocumentChunk
from rag.models import ChunkResult, SearchFilter

logger = get_logger(__name__)


def deterministic_uuid(value: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, value))


class UpsertResult(BaseModel):
    doc_id: str
    total_upserted: int
    failed: int
    duration_ms: int


class VectorStore:
    def __init__(self):
        settings = get_settings()
        self.collection_name = settings.QDRANT_COLLECTION_NAME
        self.client = get_qdrant_client()

    def upsert_chunks(self, chunk_vector_pairs: list[tuple[DocumentChunk, list[float]]]) -> UpsertResult:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        start = time.perf_counter()
        failed = 0
        upserted = 0
        doc_id = chunk_vector_pairs[0][0].doc_id if chunk_vector_pairs else ""

        points: list[PointStruct] = []
        for chunk, vector in chunk_vector_pairs:
            try:
                payload = {
                    "chunk_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "char_start": chunk.char_start,
                    "char_end": chunk.char_end,
                    **chunk.metadata,
                }
                points.append(
                    PointStruct(
                        id=deterministic_uuid(chunk.chunk_id),
                        vector=vector,
                        payload=payload,
                    )
                )
            except Exception:  # noqa: BLE001
                failed += 1

        for start_idx in range(0, len(points), 100):
            batch = points[start_idx : start_idx + 100]
            self.client.upsert(collection_name=self.collection_name, points=batch)
            upserted += len(batch)

        duration_ms = int((time.perf_counter() - start) * 1000)
        result = UpsertResult(
            doc_id=doc_id,
            total_upserted=upserted,
            failed=failed,
            duration_ms=duration_ms,
        )

        logger.info(
            "Vector upsert completed",
            extra={
                "doc_id": result.doc_id,
                "total_upserted": result.total_upserted,
                "failed": result.failed,
                "duration_ms": result.duration_ms,
            },
        )
        return result

    def delete_by_doc_id(self, doc_id: str) -> int:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        doc_filter = Filter(
            must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
        )
        count_response = self.client.count(
            collection_name=self.collection_name,
            count_filter=doc_filter,
            exact=True,
        )
        total = int(getattr(count_response, "count", 0))

        self.client.delete(collection_name=self.collection_name, points_selector=doc_filter)
        return total

    def collection_stats(self) -> dict:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        info = self.client.get_collection(self.collection_name)
        vector_size = info.config.params.vectors.size
        total_vectors = int(getattr(info, "vectors_count", 0) or 0)
        return {
            "total_vectors": total_vectors,
            "collection_name": self.collection_name,
            "vector_size": int(vector_size),
        }

    def count_by_doc_id(self, doc_id: str) -> int:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        doc_filter = Filter(
            must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
        )
        count_response = self.client.count(
            collection_name=self.collection_name,
            count_filter=doc_filter,
            exact=True,
        )
        return int(getattr(count_response, "count", 0))

    def semantic_search(
        self,
        query_vector: list[float],
        top_k: int,
        score_threshold: float,
        filters: SearchFilter,
    ) -> list[ChunkResult]:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        start = time.perf_counter()

        must_conditions: list[FieldCondition] = []
        if filters.doc_ids:
            must_conditions.append(
                FieldCondition(key="doc_id", match=MatchAny(any=filters.doc_ids))
            )
        if filters.doc_types:
            must_conditions.append(
                FieldCondition(key="doc_type", match=MatchAny(any=filters.doc_types))
            )
        if filters.filename:
            must_conditions.append(
                FieldCondition(key="filename", match=MatchText(text=filters.filename))
            )

        query_filter = Filter(must=must_conditions) if must_conditions else None

        scored_points = self._search_points(
            query_vector=query_vector,
            top_k=top_k,
            query_filter=query_filter,
            score_threshold=score_threshold,
        )

        results: list[ChunkResult] = []
        for point in scored_points:
            payload = point.payload or {}
            metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
            if not metadata:
                known_keys = {
                    "chunk_id",
                    "doc_id",
                    "text",
                    "chunk_index",
                    "char_start",
                    "char_end",
                    "filename",
                    "doc_type",
                    "source_url",
                    "page_count",
                }
                metadata = {key: value for key, value in payload.items() if key not in known_keys}

            chunk_index = payload.get("chunk_index")
            char_start = payload.get("char_start")
            char_end = payload.get("char_end")

            results.append(
                ChunkResult(
                    chunk_id=str(payload.get("chunk_id") or ""),
                    doc_id=str(payload.get("doc_id") or ""),
                    text=str(payload.get("text") or ""),
                    score=float(point.score),
                    chunk_index=int(chunk_index) if chunk_index is not None else 0,
                    char_start=int(char_start) if char_start is not None else 0,
                    char_end=int(char_end) if char_end is not None else 0,
                    filename=payload.get("filename"),
                    doc_type=payload.get("doc_type"),
                    source_url=payload.get("source_url"),
                    page_count=int(payload["page_count"]) if payload.get("page_count") is not None else None,
                    metadata=metadata,
                )
            )

        results.sort(key=lambda item: item.score, reverse=True)

        duration_ms = int((time.perf_counter() - start) * 1000)
        vector_norm = sqrt(sum(float(value) * float(value) for value in query_vector)) if query_vector else 0.0
        logger.info(
            "Semantic search completed",
            extra={
                "query_vector_norm": round(vector_norm, 6),
                "top_k": top_k,
                "filters_applied": {
                    "doc_ids": filters.doc_ids,
                    "doc_types": filters.doc_types,
                    "filename": filters.filename,
                },
                "results_returned": len(results),
                "search_ms": duration_ms,
            },
        )

        return results

    def _search_points(
        self,
        query_vector: list[float],
        top_k: int,
        query_filter: Filter | None,
        score_threshold: float,
    ) -> list:
        if self.client is None:
            raise RuntimeError("Qdrant client is unavailable")

        # qdrant-client >=1.17 prefers query_points and no longer exposes .search on QdrantClient.
        if hasattr(self.client, "query_points"):
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                limit=top_k,
                query_filter=query_filter,
                score_threshold=score_threshold,
                with_payload=True,
            )
            return list(getattr(response, "points", []) or [])

        if hasattr(self.client, "search"):
            return list(
                self.client.search(
                    collection_name=self.collection_name,
                    query_vector=query_vector,
                    limit=top_k,
                    query_filter=query_filter,
                    score_threshold=score_threshold,
                    with_payload=True,
                )
            )

        raise RuntimeError(
            "Current qdrant-client does not support query_points or search APIs required for semantic retrieval"
        )


_vector_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store
