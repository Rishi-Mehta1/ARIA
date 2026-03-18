"""Semantic search orchestration service."""

from __future__ import annotations

import asyncio
import time

from core.config import get_settings
from rag.bm25_index import get_bm25_index
from rag.context_packer import get_context_packer
from rag.embedder import get_embedder
from rag.fusion import reciprocal_rank_fusion
from rag.models import (
    CitedChunk,
    HybridSearchRequest,
    HybridSearchResponse,
    RAGContext,
    RAGRequest,
    RerankRequest,
    SearchFilter,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from rag.reranker import get_reranker
from rag.vector_store import get_vector_store


class SemanticSearcher:
    def __init__(self, embedder=None, vector_store=None, bm25_index=None):
        self.embedder = embedder or get_embedder()
        self.vector_store = vector_store or get_vector_store()
        self.bm25_index = bm25_index or get_bm25_index()
        self.reranker = get_reranker()
        self.context_packer = get_context_packer()

    def search(self, request: SemanticSearchRequest) -> SemanticSearchResponse:
        if request.top_k < 1 or request.top_k > 20:
            raise ValueError("top_k must be between 1 and 20")

        query = request.query.strip()
        if not query:
            raise ValueError("query must be a non-empty string")

        start = time.perf_counter()
        query_vector = self.embedder.embed_query(query)
        results = self.vector_store.semantic_search(
            query_vector=query_vector,
            top_k=request.top_k,
            score_threshold=request.score_threshold,
            filters=request.filters,
        )
        search_ms = int((time.perf_counter() - start) * 1000)

        settings = get_settings()
        return SemanticSearchResponse(
            query=query,
            results=results,
            total_returned=len(results),
            search_ms=search_ms,
            model_used=settings.EMBEDDING_MODEL_NAME,
        )

    def search_by_doc(self, query: str, doc_id: str, top_k: int = 5) -> SemanticSearchResponse:
        request = SemanticSearchRequest(
            query=query,
            top_k=top_k,
            filters=SearchFilter(doc_ids=[doc_id]),
        )
        return self.search(request)

    async def hybrid_search(self, request: HybridSearchRequest) -> HybridSearchResponse:
        if request.top_k < 1 or request.top_k > 20:
            raise ValueError("top_k must be between 1 and 20")

        query = request.query.strip()
        if not query:
            raise ValueError("query must be a non-empty string")

        start = time.perf_counter()
        loop = asyncio.get_running_loop()

        def run_semantic():
            query_vector = self.embedder.embed_query(query)
            return self.vector_store.semantic_search(
                query_vector=query_vector,
                top_k=request.top_k * 2,
                score_threshold=0.0,
                filters=request.filters,
            )

        def run_bm25():
            return self.bm25_index.search(
                query=query,
                top_k=request.top_k * 2,
                filters=request.filters,
            )

        semantic_future = loop.run_in_executor(None, run_semantic)
        bm25_future = loop.run_in_executor(None, run_bm25)
        semantic_results, bm25_results = await asyncio.gather(semantic_future, bm25_future)

        fused = reciprocal_rank_fusion(
            semantic_results=semantic_results,
            bm25_results=bm25_results,
            k=request.rrf_k,
            semantic_weight=request.semantic_weight,
            bm25_weight=request.bm25_weight,
        )

        thresholded = [result for result in fused if result.score >= request.score_threshold]
        trimmed = thresholded[: request.top_k]

        semantic_ids = {result.chunk_id for result in semantic_results}
        bm25_ids = {chunk.chunk_id for chunk, _ in bm25_results}

        overlap_count = len(semantic_ids & bm25_ids)
        semantic_only = len(semantic_ids - bm25_ids)
        bm25_only = len(bm25_ids - semantic_ids)

        search_ms = int((time.perf_counter() - start) * 1000)
        return HybridSearchResponse(
            query=query,
            results=trimmed,
            total_returned=len(trimmed),
            semantic_count=semantic_only,
            bm25_count=bm25_only,
            overlap_count=overlap_count,
            search_ms=search_ms,
            semantic_weight=request.semantic_weight,
            bm25_weight=request.bm25_weight,
        )

    async def retrieve_and_rerank(self, request: RAGRequest | RerankRequest) -> RAGContext:
        if isinstance(request, RerankRequest):
            rag_request = RAGRequest(
                query=request.query,
                top_k=request.top_k,
                top_n_rerank=request.rerank_top_n,
                score_threshold=request.score_threshold,
                filters=request.filters,
                use_hybrid=request.use_hybrid,
                semantic_weight=request.semantic_weight,
                bm25_weight=request.bm25_weight,
                rrf_k=request.rrf_k,
                max_context_chars=request.max_context_chars,
            )
        else:
            rag_request = request

        if rag_request.top_k < 1 or rag_request.top_k > 20:
            raise ValueError("top_k must be between 1 and 20")

        query = rag_request.query.strip()
        if not query:
            raise ValueError("query must be a non-empty string")

        start_total = time.perf_counter()

        retrieval_start = time.perf_counter()
        candidate_top_k = min(20, rag_request.top_k * 3)
        strategy = "hybrid" if rag_request.use_hybrid else "semantic"

        if rag_request.use_hybrid:
            retrieval_response = await self.hybrid_search(
                HybridSearchRequest(
                    query=query,
                    top_k=candidate_top_k,
                    score_threshold=0.0,
                    filters=rag_request.filters,
                    semantic_weight=rag_request.semantic_weight,
                    bm25_weight=rag_request.bm25_weight,
                    rrf_k=rag_request.rrf_k,
                )
            )
            candidates = retrieval_response.results
        else:
            retrieval_response = self.search(
                SemanticSearchRequest(
                    query=query,
                    top_k=candidate_top_k,
                    score_threshold=0.0,
                    filters=rag_request.filters,
                )
            )
            candidates = retrieval_response.results
        retrieval_ms = int((time.perf_counter() - retrieval_start) * 1000)
        chunks_retrieved = len(candidates)

        rerank_start = time.perf_counter()
        reranked = self.reranker.rerank(query=query, chunks=candidates, top_n=rag_request.top_n_rerank)
        rerank_ms = int((time.perf_counter() - rerank_start) * 1000)

        filtered = [chunk for chunk in reranked if chunk.score >= rag_request.score_threshold]
        chunks_after_rerank = len(filtered)
        packed = self.context_packer.pack(
            query=query,
            chunks=filtered,
            config=self.context_packer.get_default_config(
                max_context_chars=rag_request.max_context_chars,
                max_chunks=rag_request.top_n_rerank,
            ),
        )

        chunk_by_id = {chunk.chunk_id: chunk for chunk in filtered}
        sources: list[CitedChunk] = []
        citation_map = {}
        for citation in packed.cited_chunks:
            sources.append(
                CitedChunk(
                    citation_index=citation.citation_index,
                    chunk_id=citation.chunk_id,
                    doc_id=citation.doc_id,
                    filename=citation.filename,
                    source_url=citation.source_url,
                    char_start=citation.char_start,
                    char_end=citation.char_end,
                    score=citation.score,
                )
            )
            mapped_chunk = chunk_by_id.get(citation.chunk_id)
            if mapped_chunk is not None:
                citation_map[citation.citation_index] = mapped_chunk

        total_ms = int((time.perf_counter() - start_total) * 1000)
        return RAGContext(
            query=query,
            strategy=strategy,
            packed=packed,
            reranked_chunks=filtered,
            sources=sources,
            citation_map=citation_map,
            retrieval_ms=retrieval_ms,
            rerank_ms=rerank_ms,
            total_ms=total_ms,
            backend_used=self.reranker.config.backend.value,
            chunks_retrieved=chunks_retrieved,
            chunks_after_rerank=chunks_after_rerank,
            chunks_in_context=packed.chunks_included,
        )


_searcher: SemanticSearcher | None = None


def get_searcher() -> SemanticSearcher:
    global _searcher
    if _searcher is None:
        _searcher = SemanticSearcher()
    return _searcher
