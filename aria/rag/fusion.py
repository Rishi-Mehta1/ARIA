"""Result fusion strategies for hybrid retrieval."""

from __future__ import annotations

from ingestion.chunker import DocumentChunk
from rag.models import ChunkResult


def reciprocal_rank_fusion(
    semantic_results: list[ChunkResult],
    bm25_results: list[tuple[DocumentChunk, float]],
    k: int = 60,
    semantic_weight: float = 0.7,
    bm25_weight: float = 0.3,
) -> list[ChunkResult]:
    semantic_rank: dict[str, int] = {
        result.chunk_id: rank for rank, result in enumerate(semantic_results, start=1)
    }
    bm25_rank: dict[str, int] = {
        chunk.chunk_id: rank for rank, (chunk, _) in enumerate(bm25_results, start=1)
    }

    semantic_map: dict[str, ChunkResult] = {result.chunk_id: result for result in semantic_results}
    bm25_map: dict[str, DocumentChunk] = {chunk.chunk_id: chunk for chunk, _ in bm25_results}

    all_chunk_ids = set(semantic_rank) | set(bm25_rank)
    fused: list[tuple[str, float]] = []

    for chunk_id in all_chunk_ids:
        semantic_component = 0.0
        bm25_component = 0.0

        if chunk_id in semantic_rank:
            semantic_component = semantic_weight / (k + semantic_rank[chunk_id])
        if chunk_id in bm25_rank:
            bm25_component = bm25_weight / (k + bm25_rank[chunk_id])

        fused.append((chunk_id, semantic_component + bm25_component))

    fused.sort(key=lambda item: item[1], reverse=True)

    results: list[ChunkResult] = []
    for chunk_id, fused_score in fused:
        if chunk_id in semantic_map:
            semantic_result = semantic_map[chunk_id]
            results.append(
                ChunkResult(
                    chunk_id=semantic_result.chunk_id,
                    doc_id=semantic_result.doc_id,
                    text=semantic_result.text,
                    score=float(fused_score),
                    chunk_index=semantic_result.chunk_index,
                    char_start=semantic_result.char_start,
                    char_end=semantic_result.char_end,
                    filename=semantic_result.filename,
                    doc_type=semantic_result.doc_type,
                    source_url=semantic_result.source_url,
                    page_count=semantic_result.page_count,
                    metadata=semantic_result.metadata,
                )
            )
            continue

        chunk = bm25_map[chunk_id]
        metadata = chunk.metadata or {}
        results.append(
            ChunkResult(
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                text=chunk.text,
                score=float(fused_score),
                chunk_index=chunk.chunk_index,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                filename=metadata.get("filename"),
                doc_type=metadata.get("doc_type"),
                source_url=metadata.get("source_url"),
                page_count=metadata.get("page_count"),
                metadata=metadata,
            )
        )

    return results
