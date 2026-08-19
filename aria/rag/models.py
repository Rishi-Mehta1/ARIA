"""Shared RAG domain models for semantic retrieval flows."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rag.context_packer import PackedContext


class SearchFilter(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "doc_ids": ["cb49ef2a-b6d5-463d-877b-5c2851f499a9"],
                "doc_types": ["txt"],
                "filename": "architecture-notes",
            }
        }
    )

    doc_ids: list[str] | None = None
    doc_types: list[str] | None = None
    filename: str | None = None


class ChunkResult(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                "text": "PostgreSQL failover requires synchronized cutover windows.",
                "score": 0.93,
                "chunk_index": 3,
                "char_start": 620,
                "char_end": 705,
                "filename": "architecture-notes.txt",
                "doc_type": "txt",
                "source_url": None,
                "page_count": None,
                "metadata": {"section": "failover"},
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What does the document say about failover?",
                "top_k": 5,
                "score_threshold": 0.0,
                "filters": {
                    "doc_ids": ["cb49ef2a-b6d5-463d-877b-5c2851f499a9"],
                    "doc_types": ["txt"],
                    "filename": "architecture-notes",
                },
            }
        }
    )

    query: str
    top_k: int = 5
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)


class SemanticSearchResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What does the document say about failover?",
                "results": [
                    {
                        "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "text": "PostgreSQL failover requires synchronized cutover windows.",
                        "score": 0.93,
                        "chunk_index": 3,
                        "char_start": 620,
                        "char_end": 705,
                        "filename": "architecture-notes.txt",
                        "doc_type": "txt",
                        "source_url": None,
                        "page_count": None,
                        "metadata": {"section": "failover"},
                    }
                ],
                "total_returned": 1,
                "search_ms": 27,
                "model_used": "all-MiniLM-L6-v2",
            }
        }
    )

    query: str
    results: list[ChunkResult]
    total_returned: int
    search_ms: int
    model_used: str


class HybridSearchRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize failover strategy",
                "top_k": 5,
                "score_threshold": 0.0,
                "filters": {
                    "doc_ids": ["cb49ef2a-b6d5-463d-877b-5c2851f499a9"],
                    "doc_types": ["txt"],
                    "filename": "architecture-notes",
                },
                "semantic_weight": 0.7,
                "bm25_weight": 0.3,
                "rrf_k": 60,
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize failover strategy",
                "results": [
                    {
                        "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "text": "PostgreSQL failover requires synchronized cutover windows.",
                        "score": 0.93,
                        "chunk_index": 3,
                        "char_start": 620,
                        "char_end": 705,
                        "filename": "architecture-notes.txt",
                        "doc_type": "txt",
                        "source_url": None,
                        "page_count": None,
                        "metadata": {"section": "failover"},
                    }
                ],
                "total_returned": 1,
                "semantic_count": 5,
                "bm25_count": 5,
                "overlap_count": 2,
                "search_ms": 36,
                "semantic_weight": 0.7,
                "bm25_weight": 0.3,
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What are migration risks?",
                "top_k": 10,
                "score_threshold": 0.0,
                "filters": {
                    "doc_ids": ["cb49ef2a-b6d5-463d-877b-5c2851f499a9"],
                    "doc_types": ["txt"],
                    "filename": "architecture-notes",
                },
                "semantic_weight": 0.7,
                "bm25_weight": 0.3,
                "rrf_k": 60,
                "rerank_top_n": 5,
                "max_context_chars": 6000,
                "use_hybrid": True,
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What are migration risks?",
                "packed_context": {
                    "context_string": "[1] PostgreSQL failover requires synchronized cutover windows.",
                    "cited_chunks": [],
                    "citation_map": {},
                    "total_chars": 68,
                    "chunks_included": 1,
                    "chunks_dropped": 0,
                },
                "reranked_chunks": [
                    {
                        "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "text": "PostgreSQL failover requires synchronized cutover windows.",
                        "score": 0.93,
                        "chunk_index": 3,
                        "char_start": 620,
                        "char_end": 705,
                        "filename": "architecture-notes.txt",
                        "doc_type": "txt",
                        "source_url": None,
                        "page_count": None,
                        "metadata": {"section": "failover"},
                    }
                ],
                "total_returned": 1,
                "retrieval_ms": 32,
                "rerank_ms": 9,
                "total_ms": 41,
                "backend_used": "none",
            }
        }
    )

    query: str
    packed_context: PackedContext
    reranked_chunks: list[ChunkResult]
    total_returned: int
    retrieval_ms: int
    rerank_ms: int
    total_ms: int
    backend_used: str


class CitedChunk(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "citation_index": 1,
                "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                "filename": "architecture-notes.txt",
                "source_url": None,
                "char_start": 620,
                "char_end": 705,
                "score": 0.93,
            }
        }
    )

    citation_index: int
    chunk_id: str
    doc_id: str
    filename: str | None
    source_url: str | None
    char_start: int
    char_end: int
    score: float


class RAGRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize failover approach",
                "top_k": 10,
                "top_n_rerank": 5,
                "score_threshold": 0.0,
                "filters": {
                    "doc_ids": ["cb49ef2a-b6d5-463d-877b-5c2851f499a9"],
                    "doc_types": ["txt"],
                    "filename": "architecture-notes",
                },
                "use_hybrid": True,
                "semantic_weight": 0.7,
                "bm25_weight": 0.3,
                "rrf_k": 60,
                "max_context_chars": 12000,
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize failover approach",
                "answer": "The document recommends coordinated cutover windows and rollback checkpoints.",
                "reasoning": None,
                "sources": [
                    {
                        "citation_index": 1,
                        "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "filename": "architecture-notes.txt",
                        "source_url": None,
                        "char_start": 620,
                        "char_end": 705,
                        "score": 0.93,
                    }
                ],
                "citation_map": {
                    "1": {
                        "chunk_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9:3",
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "text": "PostgreSQL failover requires synchronized cutover windows.",
                        "score": 0.93,
                        "chunk_index": 3,
                        "char_start": 620,
                        "char_end": 705,
                        "filename": "architecture-notes.txt",
                        "doc_type": "txt",
                        "source_url": None,
                        "page_count": None,
                        "metadata": {"section": "failover"},
                    }
                },
                "strategy": "hybrid",
                "retrieval_ms": 31,
                "rerank_ms": 11,
                "generate_ms": 23,
                "total_ms": 65,
                "llm_model": "openrouter/test-model",
                "embedding_model": "all-MiniLM-L6-v2",
                "chunks_retrieved": 8,
                "chunks_after_rerank": 5,
                "chunks_in_context": 3,
            }
        }
    )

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
