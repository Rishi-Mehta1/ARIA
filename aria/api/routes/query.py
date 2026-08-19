"""Query endpoints."""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, HTTPException, Query
from openai import APIConnectionError, APIStatusError, RateLimitError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.config import get_settings
from graph.nl_translator import get_nl_translator
from graph.query_models import EntityLookupResult, GraphPath, NLGraphResponse, TraversalResult
from graph.viz_builder import VizBuilder
from graph.viz_models import VizGraph
from ingestion.models import DocumentStatus
from ingestion.registry import get_registry
from rag.context_packer import PackedContext
from rag.fusion_context import serialize_graph_result
from rag.generator import GeneratorConfig, get_generator
from rag.fusion_pipeline import FusionRequest, FusionResponse, get_fusion_pipeline
from rag.models import (
    ChunkResult,
    HybridSearchRequest,
    HybridSearchResponse,
    RAGRequest,
    RAGResponse,
    RerankRequest,
    RerankResponse,
    SearchFilter,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from rag.searcher import get_searcher
from rag.vector_store import get_vector_store

router = APIRouter(prefix="/query", tags=["Query"])


class RAGEndpointRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "What does the architecture doc say about PostgreSQL failover?",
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
                "max_context_chars": 12000,
                "include_reasoning": False,
                "include_sources": True,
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
    max_context_chars: int = Field(default=12000, ge=500)
    include_reasoning: bool = False
    include_sources: bool = True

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


class GraphQueryRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "How is Rishi Mehta connected to Gujarat?",
                "max_hops": 2,
                "limit": 50,
                "return_viz": True,
                "answer_query": True,
                "include_reasoning": False,
            }
        }
    )

    query: str = Field(min_length=1)
    max_hops: int = Field(default=2, ge=1, le=3)
    limit: int = Field(default=50, ge=1, le=200)
    return_viz: bool = True
    answer_query: bool = False
    include_reasoning: bool = False


class GraphQueryResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "How is Rishi Mehta connected to Gujarat?",
                "nl_result": {
                    "original_query": "How is Rishi Mehta connected to Gujarat?",
                    "intent": "find_connection",
                    "confidence": 0.92,
                    "reasoning": "Both entities appear in relationship traversal requests.",
                    "resolved_entities": ["Rishi Mehta", "Gujarat"],
                    "unresolved": [],
                    "cypher_used": "MATCH path = ... RETURN path",
                    "result": {"items": []},
                    "translation_ms": 14,
                    "execution_ms": 20,
                    "total_ms": 34,
                },
                "viz_graph": {
                    "nodes": [],
                    "edges": [],
                    "total_nodes": 0,
                    "total_edges": 0,
                    "center_node": "Rishi Mehta",
                    "hop_depth": 2,
                    "layout_hint": "force",
                },
                "answer": "Rishi Mehta is linked to Gujarat through a BORN_IN relation.",
                "reasoning": None,
                "translation_ms": 34,
                "generation_ms": 18,
                "total_ms": 56,
            }
        }
    )

    query: str
    nl_result: NLGraphResponse
    viz_graph: VizGraph | None
    answer: str | None
    reasoning: str | None
    translation_ms: int
    generation_ms: int | None
    total_ms: int


def _serialize_result_payload(result: object) -> dict:
    if result is None:
        return {"data": None}
    if isinstance(result, BaseModel):
        return result.model_dump()
    if isinstance(result, list):
        return {
            "items": [
                item.model_dump() if isinstance(item, BaseModel) else item
                for item in result
            ]
        }
    if isinstance(result, dict):
        return result
    return {"value": str(result)}


def _to_nl_graph_response(translated) -> NLGraphResponse:
    return NLGraphResponse(
        original_query=translated.original_query,
        intent=translated.intent.intent,
        confidence=translated.intent.confidence,
        reasoning=translated.intent.reasoning,
        resolved_entities=translated.resolved_entities,
        unresolved=translated.unresolved,
        cypher_used=translated.cypher_used,
        result=_serialize_result_payload(translated.result),
        translation_ms=translated.translation_ms,
        execution_ms=translated.execution_ms,
        total_ms=translated.translation_ms + translated.execution_ms,
    )


def _viz_from_graph_result(graph_result: object) -> VizGraph | None:
    if graph_result is None:
        return None

    if isinstance(graph_result, TraversalResult):
        return VizBuilder.from_traversal(graph_result)

    if isinstance(graph_result, EntityLookupResult):
        return VizBuilder.from_entity_lookup(graph_result)

    if isinstance(graph_result, GraphPath):
        return VizBuilder.from_graph_path(graph_result)

    if isinstance(graph_result, list):
        if graph_result and all(hasattr(item, "name") and hasattr(item, "entity_type") for item in graph_result):
            synthetic = TraversalResult(
                start_entity="query",
                hop_depth=1,
                paths=[],
                nodes=graph_result,
                edges=[],
                total_paths=0,
                traversal_ms=0,
            )
            return VizBuilder.from_traversal(synthetic)
        return VizGraph(nodes=[], edges=[], total_nodes=0, total_edges=0, center_node=None, hop_depth=None)

    if isinstance(graph_result, dict):
        return VizGraph(nodes=[], edges=[], total_nodes=0, total_edges=0, center_node=None, hop_depth=None)

    return VizGraph(nodes=[], edges=[], total_nodes=0, total_edges=0, center_node=None, hop_depth=None)


def _validate_doc_ids_queryable(doc_ids: list[str]) -> None:
    registry = get_registry()
    not_queryable: list[str] = []

    for doc_id in doc_ids:
        record = registry.get(doc_id)
        if record is None:
            not_queryable.append(f"{doc_id} (not found)")
            continue
        if record.status != DocumentStatus.COMPLETED:
            not_queryable.append(f"{doc_id} ({record.status.value})")

    if not_queryable:
        raise HTTPException(
            status_code=400,
            detail=f"The following doc_ids are not queryable: {', '.join(not_queryable)}",
        )


@router.post("/semantic", response_model=SemanticSearchResponse)
async def semantic_search(request: SemanticSearchRequest) -> SemanticSearchResponse:
    if request.filters.doc_ids:
        _validate_doc_ids_queryable(request.filters.doc_ids)

    searcher = get_searcher()
    try:
        return searcher.search(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Semantic search backend unavailable: {exc}") from exc


@router.post("/semantic/{doc_id}", response_model=SemanticSearchResponse)
async def semantic_search_by_doc(
    doc_id: str,
    query: str = Query(..., description="Query text"),
    top_k: int = Query(5, ge=1),
) -> SemanticSearchResponse:
    registry = get_registry()
    record = registry.get(doc_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if record.status != DocumentStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Document is not queryable")

    vector_store = get_vector_store()
    try:
        vector_count = vector_store.count_by_doc_id(doc_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Semantic search backend unavailable: {exc}") from exc

    if vector_count == 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Document has no indexed vectors in Qdrant. "
                "Re-run /api/v1/ingest/process/{doc_id} or use a doc_id present in vector storage."
            ),
        )

    searcher = get_searcher()
    try:
        return searcher.search_by_doc(query=query, doc_id=doc_id, top_k=top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Semantic search backend unavailable: {exc}") from exc


@router.post("/hybrid", response_model=HybridSearchResponse)
async def hybrid_search(request: HybridSearchRequest) -> HybridSearchResponse:
    if request.filters.doc_ids:
        _validate_doc_ids_queryable(request.filters.doc_ids)

    searcher = get_searcher()
    try:
        return await searcher.hybrid_search(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Hybrid search backend unavailable: {exc}") from exc


@router.post("/rerank", response_model=RerankResponse)
async def rerank_search(request: RerankRequest) -> RerankResponse:
    if request.filters.doc_ids:
        _validate_doc_ids_queryable(request.filters.doc_ids)

    searcher = get_searcher()
    try:
        rag_context = await searcher.retrieve_and_rerank(request)
        return RerankResponse(
            query=rag_context.query,
            packed_context=rag_context.packed,
            reranked_chunks=rag_context.reranked_chunks,
            total_returned=len(rag_context.reranked_chunks),
            retrieval_ms=rag_context.retrieval_ms,
            rerank_ms=rag_context.rerank_ms,
            total_ms=rag_context.total_ms,
            backend_used=rag_context.backend_used,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Rerank backend unavailable: {exc}") from exc


@router.post("/rag", response_model=RAGResponse)
async def rag_search(request: RAGEndpointRequest) -> RAGResponse:
    if request.filters.doc_ids:
        _validate_doc_ids_queryable(request.filters.doc_ids)

    rag_request = RAGRequest(
        query=request.query,
        top_k=request.top_k,
        top_n_rerank=request.top_n_rerank,
        score_threshold=request.score_threshold,
        filters=request.filters,
        use_hybrid=request.use_hybrid,
        semantic_weight=request.semantic_weight,
        bm25_weight=request.bm25_weight,
        max_context_chars=request.max_context_chars,
    )

    searcher = get_searcher()
    generator = get_generator()

    try:
        rag_context = await searcher.retrieve_and_rerank(rag_request)

        loop = asyncio.get_running_loop()
        generator_config = GeneratorConfig(
            reasoning_enabled=request.include_reasoning,
            include_sources=request.include_sources,
        )
        result = await loop.run_in_executor(
            None,
            generator.generate,
            request.query,
            rag_context.packed,
            generator_config,
        )

        sources = rag_context.sources if request.include_sources else []
        citation_map = rag_context.citation_map if request.include_sources else {}
        total_ms = rag_context.total_ms + result.generate_ms
        settings = get_settings()

        return RAGResponse(
            query=request.query,
            answer=result.answer,
            reasoning=result.reasoning if request.include_reasoning else None,
            sources=sources,
            citation_map=citation_map,
            strategy=rag_context.strategy,
            retrieval_ms=rag_context.retrieval_ms,
            rerank_ms=rag_context.rerank_ms,
            generate_ms=result.generate_ms,
            total_ms=total_ms,
            llm_model=result.model_used,
            embedding_model=settings.EMBEDDING_MODEL_NAME,
            chunks_retrieved=rag_context.chunks_retrieved,
            chunks_after_rerank=rag_context.chunks_after_rerank,
            chunks_in_context=rag_context.chunks_in_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail=f"RAG provider rate-limited request: {exc}",
        ) from exc
    except APIConnectionError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"RAG provider connection error: {exc}",
        ) from exc
    except APIStatusError as exc:
        # Preserve upstream status when available; otherwise treat as bad gateway.
        status_code = exc.status_code or 502
        raise HTTPException(
            status_code=status_code,
            detail=f"RAG provider request failed: {exc}",
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"RAG backend unavailable: {exc}") from exc


@router.post("/fusion", response_model=FusionResponse)
async def fusion_search(request: FusionRequest) -> FusionResponse:
    if request.filters.doc_ids:
        _validate_doc_ids_queryable(request.filters.doc_ids)

    fusion_pipeline = get_fusion_pipeline()
    try:
        return await fusion_pipeline.run(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Fusion backend unavailable: {exc}") from exc


@router.post("/graph", response_model=GraphQueryResponse)
async def graph_query(request: GraphQueryRequest) -> GraphQueryResponse:
    total_start = time.perf_counter()
    translator = get_nl_translator()

    try:
        nl_translation = translator.execute(
            request.query,
            max_hops=request.max_hops,
            limit=request.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=f"Graph query backend unavailable: {exc}") from exc

    viz_graph = _viz_from_graph_result(nl_translation.result) if request.return_viz else None

    answer: str | None = None
    reasoning: str | None = None
    generation_ms: int | None = None
    if request.answer_query and nl_translation.result is not None:
        graph_text = serialize_graph_result(nl_translation.result) or "No relevant graph result found."
        packed = PackedContext(
            context_string=graph_text,
            cited_chunks=[],
            citation_map={},
            total_chars=len(graph_text),
            chunks_included=0,
            chunks_dropped=0,
        )

        generator = get_generator()
        loop = asyncio.get_running_loop()
        gen_result = await loop.run_in_executor(
            None,
            generator.generate,
            request.query,
            packed,
            GeneratorConfig(
                reasoning_enabled=request.include_reasoning,
                include_sources=False,
            ),
        )
        answer = gen_result.answer
        reasoning = gen_result.reasoning if request.include_reasoning else None
        generation_ms = gen_result.generate_ms

    nl_result = _to_nl_graph_response(nl_translation)
    total_ms = int((time.perf_counter() - total_start) * 1000)
    return GraphQueryResponse(
        query=request.query,
        nl_result=nl_result,
        viz_graph=viz_graph,
        answer=answer,
        reasoning=reasoning,
        translation_ms=nl_result.total_ms,
        generation_ms=generation_ms,
        total_ms=total_ms,
    )


@router.get("/")
async def query_root() -> dict[str, object]:
    return {
        "message": "Query router live",
        "available_endpoints": ["/semantic", "/hybrid", "/rerank", "/rag", "/fusion", "/graph"],
        "coming_soon": [],
    }
