"""Graph query domain models for traversal and lookup APIs."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class HopDepth(int, Enum):
    ONE = 1
    TWO = 2
    THREE = 3


class EntityNode(BaseModel):
    name: str
    entity_type: str
    description: str | None = None
    doc_count: int = 0


class RelationEdge(BaseModel):
    source: str
    target: str
    relation: str
    context: str | None = None
    doc_id: str
    chunk_id: str


class GraphPath(BaseModel):
    nodes: list[EntityNode]
    edges: list[RelationEdge]
    path_length: int
    start_entity: str
    end_entity: str | None


class EntityLookupResult(BaseModel):
    entity: EntityNode
    direct_relations: list[RelationEdge]
    mentioned_in: list[str]
    total_relations: int


class TraversalResult(BaseModel):
    start_entity: str
    hop_depth: int
    paths: list[GraphPath]
    nodes: list[EntityNode]
    edges: list[RelationEdge]
    total_paths: int
    traversal_ms: int


class GraphSearchRequest(BaseModel):
    entity_name: str = Field(min_length=1)
    hop_depth: HopDepth = HopDepth.ONE
    relation_types: list[str] | None = None
    entity_types: list[str] | None = None
    limit: int = Field(default=50, ge=1, le=200)


class GraphSearchResponse(BaseModel):
    query: GraphSearchRequest
    result: TraversalResult
    cypher_used: str


class GraphStats(BaseModel):
    entity_count: int
    doc_count: int
    relation_count: int


class NLGraphRequest(BaseModel):
    query: str = Field(min_length=1)
    max_hops: int = Field(default=2, ge=1, le=3)
    limit: int = Field(default=50, ge=1, le=200)


class NLGraphResponse(BaseModel):
    original_query: str
    intent: str
    confidence: float
    reasoning: str | None
    resolved_entities: list[str]
    unresolved: list[str]
    cypher_used: str | None
    result: dict[str, Any]
    translation_ms: int
    execution_ms: int
    total_ms: int
