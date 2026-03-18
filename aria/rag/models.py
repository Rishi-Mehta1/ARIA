"""Shared RAG domain models for semantic retrieval flows."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from rag.context_packer import PackedContext


class SearchFilter(BaseModel):
    doc_ids: list[str] | None = None
    doc_types: list[str] | None = None
    filename: str | None = None


class ChunkResult(BaseModel):
    chunk_id: str
    doc_id: str
    text: str
    score: float
    chunk_index: int
    char_start: int
    char_end: int
    filename: str | None
    doc_type: str | None
    source_url: str | None
    page_count: int | None
    metadata: dict = Field(default_factory=dict)


class SemanticSearchRequest(BaseModel):
    query: str
    top_k: int = 5
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)


class SemanticSearchResponse(BaseModel):
    query: str
    results: list[ChunkResult]
    total_returned: int
    search_ms: int
    model_used: str


class HybridSearchRequest(BaseModel):
    query: str
    top_k: int = 5
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)
    semantic_weight: float = 0.7
    bm25_weight: float = 0.3
    rrf_k: int = 60

    @model_validator(mode="after")
    def weights_must_sum_to_one(self):
        if abs((self.semantic_weight + self.bm25_weight) - 1.0) > 1e-6:
            raise ValueError("semantic_weight + bm25_weight must equal 1.0")
        return self


class HybridSearchResponse(BaseModel):
    query: str
    results: list[ChunkResult]
    total_returned: int
    semantic_count: int
    bm25_count: int
    overlap_count: int
    search_ms: int
    semantic_weight: float
    bm25_weight: float


class RerankRequest(BaseModel):
    query: str
    top_k: int = 5
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)
    semantic_weight: float = 0.7
    bm25_weight: float = 0.3
    rrf_k: int = 60
    rerank_top_n: int = 5
    max_context_chars: int = 6000
    use_hybrid: bool = True

    @model_validator(mode="after")
    def weights_must_sum_to_one(self):
        if abs((self.semantic_weight + self.bm25_weight) - 1.0) > 1e-6:
            raise ValueError("semantic_weight + bm25_weight must equal 1.0")
        return self


class RerankResponse(BaseModel):
    query: str
    packed_context: PackedContext
    reranked_chunks: list[ChunkResult]
    total_returned: int
    retrieval_ms: int
    rerank_ms: int
    total_ms: int
    backend_used: str


class CitedChunk(BaseModel):
    citation_index: int
    chunk_id: str
    doc_id: str
    filename: str | None
    source_url: str | None
    char_start: int
    char_end: int
    score: float


class RAGRequest(BaseModel):
    query: str
    top_k: int = 10
    top_n_rerank: int = 5
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)
    use_hybrid: bool = True
    semantic_weight: float = 0.7
    bm25_weight: float = 0.3
    rrf_k: int = 60
    max_context_chars: int = 12000

    @model_validator(mode="after")
    def weights_must_sum_to_one(self):
        if abs((self.semantic_weight + self.bm25_weight) - 1.0) > 1e-6:
            raise ValueError("semantic_weight + bm25_weight must equal 1.0")
        return self


class FuserConfig(BaseModel):
    max_total_chars: int = 14000
    rag_char_budget: int = 9000
    graph_char_budget: int = 4000
    graph_first: bool = False


class RAGContext(BaseModel):
    query: str
    strategy: str
    packed: PackedContext
    reranked_chunks: list[ChunkResult]
    sources: list[CitedChunk]
    citation_map: dict[int, ChunkResult]
    retrieval_ms: int
    rerank_ms: int
    total_ms: int
    backend_used: str
    chunks_retrieved: int
    chunks_after_rerank: int
    chunks_in_context: int


class RAGResponse(BaseModel):
    query: str
    answer: str
    reasoning: str | None
    sources: list[CitedChunk]
    citation_map: dict[int, ChunkResult]
    strategy: str
    retrieval_ms: int
    rerank_ms: int
    generate_ms: int
    total_ms: int
    llm_model: str
    embedding_model: str
    chunks_retrieved: int
    chunks_after_rerank: int
    chunks_in_context: int
