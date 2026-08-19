"""Fusion pipeline combining document retrieval and knowledge graph context."""

from __future__ import annotations

import asyncio
import time

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.logger import get_logger
from graph.nl_translator import get_nl_translator
from rag.context_packer import PackedContext
from rag.fusion_context import get_context_fuser
from rag.generator import GeneratorConfig, get_generator
from rag.models import ChunkResult, CitedChunk, FuserConfig, RAGRequest, SearchFilter
from rag.searcher import get_searcher

logger = get_logger(__name__)

FUSION_SYSTEM_PROMPT = """You are ARIA, a research assistant with access to both document chunks
and a structured knowledge graph.
Answer using ALL provided context - both [DOCUMENT CONTEXT] and
[KNOWLEDGE GRAPH CONTEXT] sections.
Rules:
- Cite document chunks with [N] inline markers
- Reference graph relationships explicitly when relevant
- If contexts contradict, note the discrepancy
- Never fabricate facts not present in either context
- If context is insufficient, say so directly
"""


class FusionRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize architectural risks using docs and graph",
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
                "max_total_chars": 14000,
                "rag_char_budget": 9000,
                "graph_char_budget": 4000,
                "graph_first": False,
                "include_reasoning": False,
                "include_sources": True,
                "run_graph": True,
            }
        }
    )

    query: str = Field(min_length=1)
    top_k: int = Field(default=10, ge=1, le=20)
    top_n_rerank: int = Field(default=5, ge=1, le=20)
    score_threshold: float = 0.0
    filters: SearchFilter = Field(default_factory=SearchFilter)
    use_hybrid: bool = True
    semantic_weight: float = 0.7
    bm25_weight: float = 0.3
    max_total_chars: int = Field(default=14000, ge=1000)
    rag_char_budget: int = Field(default=9000, ge=500)
    graph_char_budget: int = Field(default=4000, ge=200)
    graph_first: bool = False
    include_reasoning: bool = False
    include_sources: bool = True
    run_graph: bool = True

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("query must be a non-empty string")
        return cleaned

    @model_validator(mode="after")
    def weights_must_sum_to_one(self):
        if abs((self.semantic_weight + self.bm25_weight) - 1.0) > 1e-6:
            raise ValueError("semantic_weight + bm25_weight must equal 1.0")
        return self


class FusionResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "Summarize architectural risks using docs and graph",
                "answer": "The highest risk is failover timing, with graph dependencies around shared services.",
                "reasoning": None,
                "sources": [],
                "citation_map": {},
                "fusion_strategy": "fused",
                "graph_intent": "find_connection",
                "graph_confidence": 0.9,
                "resolved_entities": ["PostgreSQL", "Failover"],
                "unresolved_entities": [],
                "rag_retrieval_ms": 40,
                "graph_retrieval_ms": 28,
                "fusion_ms": 3,
                "generate_ms": 18,
                "total_ms": 90,
                "rag_chunks_used": 3,
                "graph_entities_used": 4,
                "graph_relations_used": 3,
                "llm_model": "openrouter/test-model",
            }
        }
    )

    query: str
    answer: str
    reasoning: str | None
    sources: list[CitedChunk]
    citation_map: dict[int, ChunkResult]
    fusion_strategy: str
    graph_intent: str | None
    graph_confidence: float | None
    resolved_entities: list[str]
    unresolved_entities: list[str]
    rag_retrieval_ms: int
    graph_retrieval_ms: int
    fusion_ms: int
    generate_ms: int
    total_ms: int
    rag_chunks_used: int
    graph_entities_used: int
    graph_relations_used: int
    llm_model: str


class FusionPipeline:
    def __init__(self, searcher=None, nl_translator=None, context_fuser=None, generator=None) -> None:
        self.searcher = searcher or get_searcher()
        self.nl_translator = nl_translator or get_nl_translator()
        self.context_fuser = context_fuser or get_context_fuser()
        self.generator = generator or get_generator()

    async def run(self, request: FusionRequest) -> FusionResponse:
        start_total = time.perf_counter()
        loop = asyncio.get_running_loop()

        rag_request = RAGRequest(
            query=request.query,
            top_k=request.top_k,
            top_n_rerank=request.top_n_rerank,
            score_threshold=request.score_threshold,
            filters=request.filters,
            use_hybrid=request.use_hybrid,
            semantic_weight=request.semantic_weight,
            bm25_weight=request.bm25_weight,
            max_context_chars=max(request.max_total_chars, request.rag_char_budget),
        )

        rag_start = time.perf_counter()
        rag_task = self.searcher.retrieve_and_rerank(rag_request)

        graph_start = time.perf_counter()
        if request.run_graph:
            graph_task = loop.run_in_executor(
                None,
                self.nl_translator.execute,
                request.query,
            )
            gather_results = await asyncio.gather(rag_task, graph_task, return_exceptions=True)
            rag_outcome, graph_outcome = gather_results[0], gather_results[1]
            graph_retrieval_ms = max(1, int((time.perf_counter() - graph_start) * 1000))
        else:
            rag_outcome = await asyncio.gather(rag_task, return_exceptions=True)
            rag_outcome = rag_outcome[0]
            graph_outcome = None
            graph_retrieval_ms = 0

        rag_context = None
        rag_retrieval_ms = max(1, int((time.perf_counter() - rag_start) * 1000))
        if isinstance(rag_outcome, Exception):
            logger.exception("Fusion RAG retrieval failed", extra={"error": str(rag_outcome)})
        else:
            rag_context = rag_outcome
            rag_retrieval_ms = max(1, int(getattr(rag_context, "total_ms", rag_retrieval_ms)))

        nl_result = None
        graph_result = None
        if isinstance(graph_outcome, Exception):
            logger.exception("Fusion graph retrieval failed", extra={"error": str(graph_outcome)})
        elif graph_outcome is not None:
            nl_result = graph_outcome
            graph_result = graph_outcome.result

        fusion_start = time.perf_counter()
        fused = self.context_fuser.fuse(
            query=request.query,
            rag_context=rag_context.packed if rag_context else None,
            graph_result=graph_result,
            config=FuserConfig(
                max_total_chars=request.max_total_chars,
                rag_char_budget=request.rag_char_budget,
                graph_char_budget=request.graph_char_budget,
                graph_first=request.graph_first,
            ),
        )
        fusion_ms = max(1, int((time.perf_counter() - fusion_start) * 1000))

        cited_chunks = rag_context.packed.cited_chunks if rag_context else []
        citation_map = rag_context.packed.citation_map if rag_context else {}

        packed_for_generation = PackedContext(
            context_string=fused.fused_context_string,
            cited_chunks=cited_chunks,
            citation_map=citation_map,
            total_chars=fused.total_chars,
            chunks_included=fused.rag_chunks_used,
            chunks_dropped=0,
        )

        generator_config = GeneratorConfig(
            system_prompt=FUSION_SYSTEM_PROMPT,
            reasoning_enabled=request.include_reasoning,
            include_sources=request.include_sources,
        )

        generate_result = await loop.run_in_executor(
            None,
            self.generator.generate,
            request.query,
            packed_for_generation,
            generator_config,
        )

        sources = rag_context.sources if (request.include_sources and rag_context) else []
        source_map = rag_context.citation_map if (request.include_sources and rag_context) else {}

        total_ms = max(1, int((time.perf_counter() - start_total) * 1000))
        return FusionResponse(
            query=request.query,
            answer=generate_result.answer,
            reasoning=generate_result.reasoning if request.include_reasoning else None,
            sources=sources,
            citation_map=source_map,
            fusion_strategy=fused.fusion_strategy,
            graph_intent=nl_result.intent.intent if nl_result else None,
            graph_confidence=nl_result.intent.confidence if nl_result else None,
            resolved_entities=nl_result.resolved_entities if nl_result else [],
            unresolved_entities=nl_result.unresolved if nl_result else [],
            rag_retrieval_ms=rag_retrieval_ms,
            graph_retrieval_ms=graph_retrieval_ms,
            fusion_ms=fusion_ms,
            generate_ms=max(1, int(generate_result.generate_ms)),
            total_ms=total_ms,
            rag_chunks_used=fused.rag_chunks_used,
            graph_entities_used=fused.graph_entities_used,
            graph_relations_used=fused.graph_relations_used,
            llm_model=generate_result.model_used,
        )


_fusion_pipeline: FusionPipeline | None = None


def get_fusion_pipeline() -> FusionPipeline:
    global _fusion_pipeline
    if _fusion_pipeline is None:
        _fusion_pipeline = FusionPipeline()
    return _fusion_pipeline
