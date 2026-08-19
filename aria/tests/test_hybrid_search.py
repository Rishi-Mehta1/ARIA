from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from ingestion.chunker import DocumentChunk
from rag.bm25_index import BM25Index
from rag.models import ChunkResult, HybridSearchRequest, SearchFilter
from rag.searcher import SemanticSearcher


class FakeEmbedder:
    def embed_query(self, query: str) -> list[float]:
        return [1.0] * 384


class FakeVectorStore:
    def __init__(self, results: list[ChunkResult]):
        self._results = results

    def semantic_search(self, query_vector, top_k, score_threshold, filters: SearchFilter):
        filtered = []
        for item in self._results:
            if filters.doc_ids and item.doc_id not in filters.doc_ids:
                continue
            if filters.doc_types and (item.doc_type or "") not in filters.doc_types:
                continue
            if filters.filename and filters.filename.lower() not in (item.filename or "").lower():
                continue
            filtered.append(item)
        return filtered[:top_k]


def make_chunk(
    chunk_id: str,
    doc_id: str,
    text: str,
    *,
    doc_type: str = "txt",
    filename: str = "sample.txt",
    index: int = 0,
) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        text=text,
        chunk_index=index,
        total_chunks=1,
        char_start=index * 10,
        char_end=index * 10 + len(text),
        metadata={
            "filename": filename,
            "doc_type": doc_type,
            "source_url": None,
            "page_count": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def make_semantic_result(chunk: DocumentChunk, score: float) -> ChunkResult:
    return ChunkResult(
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        text=chunk.text,
        score=score,
        chunk_index=chunk.chunk_index,
        char_start=chunk.char_start,
        char_end=chunk.char_end,
        filename=chunk.metadata.get("filename"),
        doc_type=chunk.metadata.get("doc_type"),
        source_url=chunk.metadata.get("source_url"),
        page_count=chunk.metadata.get("page_count"),
        metadata=chunk.metadata,
    )


@pytest.mark.asyncio
async def test_hybrid_returns_results() -> None:
    chunks = [
        make_chunk(f"c{i}", "doc-a", f"python backend semantic retrieval {i}", index=i)
        for i in range(5)
    ]
    bm25 = BM25Index()
    bm25.add_chunks(chunks)

    semantic = [make_semantic_result(chunks[i], 0.9 - (i * 0.1)) for i in range(3)]
    searcher = SemanticSearcher(embedder=FakeEmbedder(), vector_store=FakeVectorStore(semantic), bm25_index=bm25)

    response = await searcher.hybrid_search(HybridSearchRequest(query="python retrieval", top_k=5))
    assert response.results


@pytest.mark.asyncio
async def test_rrf_scores_sorted_descending() -> None:
    chunks = [make_chunk(f"s{i}", "doc-s", f"ranking token {i}", index=i) for i in range(4)]
    bm25 = BM25Index()
    bm25.add_chunks(chunks)

    semantic = [
        make_semantic_result(chunks[0], 0.92),
        make_semantic_result(chunks[1], 0.86),
        make_semantic_result(chunks[2], 0.73),
    ]
    searcher = SemanticSearcher(embedder=FakeEmbedder(), vector_store=FakeVectorStore(semantic), bm25_index=bm25)

    response = await searcher.hybrid_search(HybridSearchRequest(query="ranking token", top_k=4))
    assert response.results
    for i in range(len(response.results) - 1):
        assert response.results[i].score >= response.results[i + 1].score


def test_weights_must_sum_to_one() -> None:
    with pytest.raises(ValidationError):
        HybridSearchRequest(
            query="weights",
            semantic_weight=0.6,
            bm25_weight=0.5,
        )


@pytest.mark.asyncio
async def test_keyword_heavy_query_surfaces_bm25_hits() -> None:
    rare = make_chunk("rare-1", "doc-r", "xylophoniumdelta unique term appears here")
    common = make_chunk("common-1", "doc-r", "generic paragraph text")
    filler = make_chunk("filler-1", "doc-r", "another unrelated paragraph")

    bm25 = BM25Index()
    bm25.add_chunks([rare, common, filler])

    searcher = SemanticSearcher(
        embedder=FakeEmbedder(),
        vector_store=FakeVectorStore([]),
        bm25_index=bm25,
    )
    response = await searcher.hybrid_search(HybridSearchRequest(query="xylophoniumdelta", top_k=5))

    assert any(result.chunk_id == "rare-1" for result in response.results)


@pytest.mark.asyncio
async def test_overlap_count_correct() -> None:
    shared = make_chunk("shared-1", "doc-o", "shared overlap token")
    other = make_chunk("other-1", "doc-o", "other token")
    filler = make_chunk("filler-1", "doc-o", "different unrelated words")

    bm25 = BM25Index()
    bm25.add_chunks([shared, other, filler])

    semantic = [make_semantic_result(shared, 0.9)]
    searcher = SemanticSearcher(embedder=FakeEmbedder(), vector_store=FakeVectorStore(semantic), bm25_index=bm25)

    response = await searcher.hybrid_search(HybridSearchRequest(query="shared overlap token", top_k=5))
    assert response.overlap_count == 1


@pytest.mark.asyncio
async def test_bm25_only_hit_included() -> None:
    keyword_chunk = make_chunk("bm25-only", "doc-b", "foobarbazqux uncommon token")
    filler_a = make_chunk("filler-a", "doc-b", "generic content about systems")
    filler_b = make_chunk("filler-b", "doc-b", "another neutral paragraph")

    bm25 = BM25Index()
    bm25.add_chunks([keyword_chunk, filler_a, filler_b])

    searcher = SemanticSearcher(
        embedder=FakeEmbedder(),
        vector_store=FakeVectorStore([]),
        bm25_index=bm25,
    )

    response = await searcher.hybrid_search(HybridSearchRequest(query="foobarbazqux", top_k=5))
    assert any(item.chunk_id == "bm25-only" for item in response.results)


@pytest.mark.asyncio
async def test_filter_applied_to_both_retrievers() -> None:
    target = make_chunk("target-1", "doc-target", "target corpus keyword", filename="target.txt")
    other = make_chunk("other-1", "doc-other", "target corpus keyword", filename="other.txt")

    bm25 = BM25Index()
    bm25.add_chunks([target, other])

    semantic = [
        make_semantic_result(target, 0.9),
        make_semantic_result(other, 0.8),
    ]
    searcher = SemanticSearcher(embedder=FakeEmbedder(), vector_store=FakeVectorStore(semantic), bm25_index=bm25)

    response = await searcher.hybrid_search(
        HybridSearchRequest(
            query="target corpus keyword",
            top_k=5,
            filters=SearchFilter(doc_ids=["doc-target"]),
        )
    )
    assert response.results
    assert all(item.doc_id == "doc-target" for item in response.results)


@pytest.mark.asyncio
async def test_top_k_trims_fused_list() -> None:
    chunks = [make_chunk(f"trim-{i}", "doc-trim", f"trim token {i}", index=i) for i in range(10)]
    bm25 = BM25Index()
    bm25.add_chunks(chunks)
    semantic = [make_semantic_result(chunk, 1.0 - (idx * 0.05)) for idx, chunk in enumerate(chunks)]

    searcher = SemanticSearcher(embedder=FakeEmbedder(), vector_store=FakeVectorStore(semantic), bm25_index=bm25)
    response = await searcher.hybrid_search(HybridSearchRequest(query="trim token", top_k=3))
    assert len(response.results) == 3


def test_bm25_index_idempotent() -> None:
    bm25 = BM25Index()
    chunks = [make_chunk("idem-1", "doc-i", "idempotent index chunk")]

    bm25.add_chunks(chunks)
    first_size = bm25.corpus_size()
    bm25.add_chunks(chunks)
    second_size = bm25.corpus_size()

    assert first_size == second_size == 1


def test_remove_by_doc_id() -> None:
    bm25 = BM25Index()
    chunks = [
        make_chunk("a-1", "doc-A", "alpha token one"),
        make_chunk("a-2", "doc-A", "alpha token two"),
        make_chunk("a-3", "doc-A", "alpha token three"),
        make_chunk("b-1", "doc-B", "beta token one"),
        make_chunk("b-2", "doc-B", "beta token two"),
    ]
    bm25.add_chunks(chunks)

    removed = bm25.remove_by_doc_id("doc-A")
    assert removed == 3
    assert bm25.corpus_size() == 2


def test_bm25_empty_corpus_returns_empty() -> None:
    bm25 = BM25Index()
    results = bm25.search(query="anything", top_k=5, filters=SearchFilter())
    assert results == []
