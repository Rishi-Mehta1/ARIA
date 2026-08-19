"""Graph query domain models for traversal and lookup APIs."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HopDepth(int, Enum):
    ONE = 1
    TWO = 2
    THREE = 3


class EntityNode(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Rishi Mehta",
                "entity_type": "PERSON",
                "description": "Principal engineer and author.",
                "doc_count": 5,
            }
        }
    )

    name: str
    entity_type: str
    description: str | None = None
    doc_count: int = 0


class RelationEdge(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "source": "Rishi Mehta",
                "target": "Gujarat",
                "relation": "BORN_IN",
                "context": "Known birthplace from profile notes.",
                "doc_id": "doc-1",
                "chunk_id": "chunk-1",
            }
        }
    )

    source: str
    target: str
    relation: str
    context: str | None = None
    doc_id: str
    chunk_id: str


class GraphPath(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "nodes": [
                    {
                        "name": "Rishi Mehta",
                        "entity_type": "PERSON",
                        "description": None,
                        "doc_count": 2,
                    },
                    {
                        "name": "Gujarat",
                        "entity_type": "LOCATION",
                        "description": None,
                        "doc_count": 2,
                    },
                ],
                "edges": [
                    {
                        "source": "Rishi Mehta",
                        "target": "Gujarat",
                        "relation": "BORN_IN",
                        "context": "Profile evidence.",
                        "doc_id": "doc-1",
                        "chunk_id": "chunk-1",
                    }
                ],
                "path_length": 1,
                "start_entity": "Rishi Mehta",
                "end_entity": "Gujarat",
            }
        }
    )

    nodes: list[EntityNode]
    edges: list[RelationEdge]
    path_length: int
    start_entity: str
    end_entity: str | None


class EntityLookupResult(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "entity": {
                    "name": "Rishi Mehta",
                    "entity_type": "PERSON",
                    "description": "Principal engineer and author.",
                    "doc_count": 5,
                },
                "direct_relations": [
                    {
                        "source": "Rishi Mehta",
                        "target": "Gujarat",
                        "relation": "BORN_IN",
                        "context": "Profile evidence.",
                        "doc_id": "doc-1",
                        "chunk_id": "chunk-1",
                    }
                ],
                "mentioned_in": ["doc-1", "doc-2"],
                "total_relations": 1,
            }
        }
    )

    entity: EntityNode
    direct_relations: list[RelationEdge]
    mentioned_in: list[str]
    total_relations: int


class TraversalResult(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "start_entity": "Rishi Mehta",
                "hop_depth": 2,
                "paths": [],
                "nodes": [
                    {
                        "name": "Rishi Mehta",
                        "entity_type": "PERSON",
                        "description": None,
                        "doc_count": 2,
                    },
                    {
                        "name": "Gujarat",
                        "entity_type": "LOCATION",
                        "description": None,
                        "doc_count": 1,
                    },
                ],
                "edges": [
                    {
                        "source": "Rishi Mehta",
                        "target": "Gujarat",
                        "relation": "BORN_IN",
                        "context": "Profile evidence.",
                        "doc_id": "doc-1",
                        "chunk_id": "chunk-1",
                    }
                ],
                "total_paths": 1,
                "traversal_ms": 26,
            }
        }
    )

    start_entity: str
    hop_depth: int
    paths: list[GraphPath]
    nodes: list[EntityNode]
    edges: list[RelationEdge]
    total_paths: int
    traversal_ms: int


class GraphSearchRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "entity_name": "Rishi Mehta",
                "hop_depth": 2,
                "relation_types": ["BORN_IN", "WORKED_AT"],
                "entity_types": ["PERSON", "LOCATION", "ORGANIZATION"],
                "limit": 50,
            }
        }
    )

    entity_name: str = Field(min_length=1)
    hop_depth: HopDepth = HopDepth.ONE
    relation_types: list[str] | None = None
    entity_types: list[str] | None = None
    limit: int = Field(default=50, ge=1, le=200)


class GraphSearchResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": {
                    "entity_name": "Rishi Mehta",
                    "hop_depth": 2,
                    "relation_types": ["BORN_IN"],
                    "entity_types": ["PERSON", "LOCATION"],
                    "limit": 50,
                },
                "result": {
                    "start_entity": "Rishi Mehta",
                    "hop_depth": 2,
                    "paths": [],
                    "nodes": [],
                    "edges": [],
                    "total_paths": 0,
                    "traversal_ms": 24,
                },
                "cypher_used": "MATCH path = ... RETURN path",
            }
        }
    )

    query: GraphSearchRequest
    result: TraversalResult
    cypher_used: str


class GraphStats(BaseModel):
    entity_count: int
    doc_count: int
    relation_count: int


class NLGraphRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "How is Rishi Mehta connected to Gujarat?",
                "max_hops": 2,
                "limit": 50,
            }
        }
    )

    query: str = Field(min_length=1)
    max_hops: int = Field(default=2, ge=1, le=3)
    limit: int = Field(default=50, ge=1, le=200)


class NLGraphResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "original_query": "How is Rishi Mehta connected to Gujarat?",
                "intent": "find_connection",
                "confidence": 0.93,
                "reasoning": "Both entities likely form a short path.",
                "resolved_entities": ["Rishi Mehta", "Gujarat"],
                "unresolved": [],
                "cypher_used": "MATCH path = ... RETURN path",
                "result": {"items": []},
                "translation_ms": 15,
                "execution_ms": 19,
                "total_ms": 34,
            }
        }
    )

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
