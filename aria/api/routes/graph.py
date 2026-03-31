"""Graph query endpoints."""

from __future__ import annotations

import time
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from graph.cypher_builder import CypherBuilder
from graph.models import EntityType, GraphQueryError
from graph.nl_translator import NLTranslationResult, get_nl_translator
from graph.neo4j_store import get_neo4j_store
from graph.query_models import (
    EntityLookupResult,
    EntityNode,
    GraphPath,
    NLGraphRequest,
    NLGraphResponse,
    GraphSearchRequest,
    GraphSearchResponse,
    HopDepth,
)
from graph.viz_builder import VizBuilder
from graph.viz_models import ExploreRequest, ExploreResponse, GraphOverview, VizGraph, VizNode

router = APIRouter(prefix="/graph", tags=["Graph"])


@router.get("/")
async def graph_root() -> dict:
    return {"route": "graph", "status": "ok"}


def _collect_entities_across_types(limit_per_type: int = 200) -> list[EntityNode]:
    store = get_neo4j_store()
    merged: dict[str, EntityNode] = {}
    for entity_type in EntityType:
        for node in store.get_entities_by_type(entity_type.value, limit=limit_per_type):
            existing = merged.get(node.name)
            if existing is None or node.doc_count > existing.doc_count:
                merged[node.name] = node
    return list(merged.values())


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


def _to_nl_graph_response(translated: NLTranslationResult) -> NLGraphResponse:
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


def _safe_hop_depth(value: int) -> HopDepth:
    if value <= 1:
        return HopDepth.ONE
    if value == 2:
        return HopDepth.TWO
    return HopDepth.THREE


@router.get("/entity/{name}", response_model=EntityLookupResult)
async def graph_entity_lookup(name: str) -> EntityLookupResult:
    decoded_name = unquote(name)
    store = get_neo4j_store()
    try:
        result = store.lookup_entity(decoded_name)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Entity not found")
    return result


@router.post("/search", response_model=GraphSearchResponse)
async def graph_search(request: GraphSearchRequest) -> GraphSearchResponse:
    store = get_neo4j_store()
    cypher_used, _ = CypherBuilder.traversal(
        name=request.entity_name,
        hop_depth=int(request.hop_depth),
        relation_types=request.relation_types,
        entity_types=request.entity_types,
        limit=request.limit,
    )

    try:
        result = store.traverse(request)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return GraphSearchResponse(query=request, result=result, cypher_used=cypher_used)


@router.get("/connection", response_model=GraphPath)
async def graph_connection(
    source: str = Query(..., min_length=1),
    target: str = Query(..., min_length=1),
    max_hops: int = Query(3, ge=1, le=5),
) -> GraphPath:
    store = get_neo4j_store()
    try:
        path = store.find_connection(source=source, target=target, max_hops=max_hops)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if path is None:
        raise HTTPException(status_code=404, detail="No path found")
    return path


@router.get("/entities", response_model=list[EntityNode])
async def graph_entities(
    entity_type: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(20, ge=1, le=200),
) -> list[EntityNode]:
    store = get_neo4j_store()
    try:
        if search:
            return store.search_entities(partial_name=search, limit=limit)
        if entity_type:
            return store.get_entities_by_type(entity_type=entity_type, limit=limit)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    raise HTTPException(status_code=400, detail="Provide either entity_type or search param")


@router.get("/stats")
async def graph_stats() -> dict[str, int]:
    store = get_neo4j_store()
    try:
        return store.get_graph_stats()
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/nl-query", response_model=NLGraphResponse)
async def graph_nl_query(request: NLGraphRequest) -> NLGraphResponse:
    translator = get_nl_translator()
    try:
        translated = translator.execute(
            request.query,
            max_hops=request.max_hops,
            limit=request.limit,
        )
    except GraphQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_nl_graph_response(translated)


@router.get("/nl-query", response_model=NLGraphResponse)
async def graph_nl_query_get(
    q: str = Query(..., min_length=1),
    max_hops: int = Query(2, ge=1, le=3),
    limit: int = Query(50, ge=1, le=200),
) -> NLGraphResponse:
    translator = get_nl_translator()
    start = time.perf_counter()
    try:
        translated = translator.execute(q, max_hops=max_hops, limit=limit)
    except GraphQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _ = start
    return _to_nl_graph_response(translated)


@router.post("/explore", response_model=ExploreResponse)
async def graph_explore(request: ExploreRequest) -> ExploreResponse:
    store = get_neo4j_store()
    graph_request = GraphSearchRequest(
        entity_name=request.entity_name,
        hop_depth=request.hop_depth,
        relation_types=request.relation_types,
        entity_types=request.entity_types,
        limit=request.limit,
    )

    cypher_used, _ = CypherBuilder.traversal(
        name=graph_request.entity_name,
        hop_depth=int(graph_request.hop_depth),
        relation_types=graph_request.relation_types,
        entity_types=graph_request.entity_types,
        limit=graph_request.limit,
    )

    try:
        traversal_result = store.traverse(graph_request)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    viz_graph = VizBuilder.from_traversal(traversal_result, layout_hint=request.layout_hint)
    return ExploreResponse(
        request=request,
        graph=viz_graph,
        traversal_ms=traversal_result.traversal_ms,
        cypher_used=cypher_used,
    )


@router.get("/explore/{entity_name}", response_model=ExploreResponse)
async def graph_explore_get(
    entity_name: str,
    hop_depth: int = Query(1, ge=1, le=3),
    limit: int = Query(100, ge=1, le=200),
) -> ExploreResponse:
    decoded_name = unquote(entity_name)
    request = ExploreRequest(
        entity_name=decoded_name,
        hop_depth=_safe_hop_depth(hop_depth),
        limit=limit,
    )
    return await graph_explore(request)


@router.get("/overview", response_model=GraphOverview)
async def graph_overview() -> GraphOverview:
    store = get_neo4j_store()
    try:
        stats = store.get_graph_stats()
        entities = _collect_entities_across_types(limit_per_type=200)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    type_counts = VizBuilder.entity_type_counts(entities)
    top_entities = [VizBuilder._to_viz_node(item) for item in sorted(entities, key=lambda item: item.doc_count, reverse=True)[:10]]
    full_graph = VizBuilder.full_graph_sample(entities=entities, neo4j_store=store, limit=200)

    return GraphOverview(
        graph=full_graph,
        stats=stats,
        entity_types=type_counts,
        top_entities=top_entities,
    )


@router.get("/path-viz", response_model=VizGraph)
async def graph_path_viz(
    source: str = Query(..., min_length=1),
    target: str = Query(..., min_length=1),
    max_hops: int = Query(3, ge=1, le=5),
) -> VizGraph:
    store = get_neo4j_store()
    try:
        path = store.find_connection(source=source, target=target, max_hops=max_hops)
    except GraphQueryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if path is None:
        raise HTTPException(status_code=404, detail="No path found")

    return VizBuilder.from_graph_path(path)
