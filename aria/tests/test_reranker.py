from __future__ import annotations

import pytest

from rag.models import ChunkResult
from rag.reranker import Reranker, RerankerBackend, RerankerConfig


class FakeCrossEncoder:
    def predict(self, pairs, batch_size=16):
        return [float(idx + 1) for idx, _ in enumerate(pairs)]


class FakeCohereResult:
    def __init__(self, index: int, relevance_score: float):
        self.index = index
        self.relevance_score = relevance_score


class FakeCohereResponse:
    def __init__(self, results):
        self.results = results


class FakeCohereClient:
    def rerank(self, query, documents, model, top_n):
        _ = (query, documents, model)
        return FakeCohereResponse(
            [
                FakeCohereResult(index=2, relevance_score=0.92),
                FakeCohereResult(index=0, relevance_score=0.88),
            ][:top_n]
        )


def make_chunks(count: int) -> list[ChunkResult]:
    chunks: list[ChunkResult] = []
    for i in range(count):
        chunks.append(
            ChunkResult(
                chunk_id=f"chunk-{i}",
                doc_id="doc-1",
                text=f"sample text {i}",
                score=0.1,
                chunk_index=i,
                char_start=i * 10,
                char_end=i * 10 + 9,
                filename="a.txt",
                doc_type="txt",
                source_url=None,
                page_count=None,
                metadata={},
            )
        )
    return chunks


def test_local_reranker_returns_top_n() -> None:
    reranker = Reranker(
        config=RerankerConfig(backend=RerankerBackend.LOCAL, top_n=3),
        local_model=FakeCrossEncoder(),
    )

    output = reranker.rerank(query="hello", chunks=make_chunks(10))
    assert len(output) == 3


def test_scores_overwritten_by_reranker() -> None:
    reranker = Reranker(
        config=RerankerConfig(backend=RerankerBackend.LOCAL, top_n=3),
        local_model=FakeCrossEncoder(),
    )

    input_chunks = make_chunks(5)
    output = reranker.rerank(query="hello", chunks=input_chunks)
    assert output
    assert any(chunk.score != 0.1 for chunk in output)


def test_reranker_none_passthrough() -> None:
    reranker = Reranker(config=RerankerConfig(backend=RerankerBackend.NONE, top_n=2))
    input_chunks = make_chunks(4)

    output = reranker.rerank(query="hello", chunks=input_chunks)
    assert len(output) == 2
    assert [chunk.chunk_id for chunk in output] == ["chunk-0", "chunk-1"]


def test_reranker_sorted_descending() -> None:
    reranker = Reranker(
        config=RerankerConfig(backend=RerankerBackend.LOCAL, top_n=5),
        local_model=FakeCrossEncoder(),
    )

    output = reranker.rerank(query="hello", chunks=make_chunks(5))
    for i in range(len(output) - 1):
        assert output[i].score >= output[i + 1].score


def test_cohere_reranker() -> None:
    reranker = Reranker(
        config=RerankerConfig(backend=RerankerBackend.COHERE, top_n=2),
        cohere_client=FakeCohereClient(),
    )

    output = reranker.rerank(query="hello", chunks=make_chunks(4))
    assert len(output) == 2
    assert output[0].chunk_id == "chunk-2"
    assert output[0].score == pytest.approx(0.92)


def test_empty_input_returns_empty() -> None:
    reranker = Reranker(config=RerankerConfig(backend=RerankerBackend.NONE, top_n=5))
    assert reranker.rerank(query="hello", chunks=[]) == []
