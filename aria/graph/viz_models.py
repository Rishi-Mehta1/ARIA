"""Visualization-ready graph response models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from graph.query_models import HopDepth


class VizNode(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "Rishi Mehta",
                "label": "Rishi Mehta",
                "entity_type": "PERSON",
                "description": "Principal engineer and author.",
                "doc_count": 5,
                "properties": {"rank": 1},
            }
        }
    )

    id: str
    label: str
    entity_type: str
    description: str | None = None
    doc_count: int = 0
    properties: dict = Field(default_factory=dict)


class VizEdge(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "id": "Rishi Mehta::BORN_IN::Gujarat",
                "source": "Rishi Mehta",
                "target": "Gujarat",
                "label": "BORN_IN",
                "context": "Profile evidence",
                "doc_id": "doc-1",
                "properties": {"weight": 1.0},
            }
        }
    )

    id: str
    source: str
    target: str
    label: str
    context: str | None = None
    doc_id: str
    properties: dict = Field(default_factory=dict)


class VizGraph(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "nodes": [
                    {
                        "id": "Rishi Mehta",
                        "label": "Rishi Mehta",
                        "entity_type": "PERSON",
                        "description": None,
                        "doc_count": 2,
                        "properties": {},
                    },
                    {
                        "id": "Gujarat",
                        "label": "Gujarat",
                        "entity_type": "LOCATION",
                        "description": None,
                        "doc_count": 1,
                        "properties": {},
                    },
                ],
                "edges": [
                    {
                        "id": "Rishi Mehta::BORN_IN::Gujarat",
                        "source": "Rishi Mehta",
                        "target": "Gujarat",
                        "label": "BORN_IN",
                        "context": "Profile evidence",
                        "doc_id": "doc-1",
                        "properties": {},
                    }
                ],
                "total_nodes": 2,
                "total_edges": 1,
                "center_node": "Rishi Mehta",
                "hop_depth": 1,
                "layout_hint": "force",
            }
        }
    )

    nodes: list[VizNode] = Field(default_factory=list)
    edges: list[VizEdge] = Field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0
    center_node: str | None = None
    hop_depth: int | None = None
    layout_hint: str = "force"


class ExploreRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "entity_name": "Rishi Mehta",
                "hop_depth": 2,
                "relation_types": ["BORN_IN", "WORKED_AT"],
                "entity_types": ["PERSON", "LOCATION", "ORGANIZATION"],
                "limit": 100,
                "layout_hint": "force",
            }
        }
    )

    entity_name: str
    hop_depth: HopDepth = HopDepth.ONE
    relation_types: list[str] | None = None
    entity_types: list[str] | None = None
    limit: int = Field(default=100, ge=1, le=200)
    layout_hint: str = "force"


class ExploreResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "request": {
                    "entity_name": "Rishi Mehta",
                    "hop_depth": 1,
                    "relation_types": ["BORN_IN"],
                    "entity_types": ["PERSON", "LOCATION"],
                    "limit": 100,
                    "layout_hint": "force",
                },
                "graph": {
                    "nodes": [],
                    "edges": [],
                    "total_nodes": 0,
                    "total_edges": 0,
                    "center_node": "Rishi Mehta",
                    "hop_depth": 1,
                    "layout_hint": "force",
                },
                "traversal_ms": 22,
                "cypher_used": "MATCH path = ... RETURN path",
            }
        }
    )

    request: ExploreRequest
    graph: VizGraph
    traversal_ms: int
    cypher_used: str


class GraphOverview(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "graph": {
                    "nodes": [],
                    "edges": [],
                    "total_nodes": 0,
                    "total_edges": 0,
                    "center_node": None,
                    "hop_depth": None,
                    "layout_hint": "force",
                },
                "stats": {"entity_count": 120, "doc_count": 28, "relation_count": 340},
                "entity_types": {"PERSON": 40, "LOCATION": 20, "ORGANIZATION": 30},
                "top_entities": [],
            }
        }
    )

    graph: VizGraph
    stats: dict
    entity_types: dict[str, int]
    top_entities: list[VizNode]
