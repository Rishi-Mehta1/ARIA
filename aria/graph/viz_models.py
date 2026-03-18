"""Visualization-ready graph response models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from graph.query_models import HopDepth


class VizNode(BaseModel):
    id: str
    label: str
    entity_type: str
    description: str | None = None
    doc_count: int = 0
    properties: dict = Field(default_factory=dict)


class VizEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str
    context: str | None = None
    doc_id: str
    properties: dict = Field(default_factory=dict)


class VizGraph(BaseModel):
    nodes: list[VizNode] = Field(default_factory=list)
    edges: list[VizEdge] = Field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0
    center_node: str | None = None
    hop_depth: int | None = None
    layout_hint: str = "force"


class ExploreRequest(BaseModel):
    entity_name: str
    hop_depth: HopDepth = HopDepth.ONE
    relation_types: list[str] | None = None
    entity_types: list[str] | None = None
    limit: int = Field(default=100, ge=1, le=200)
    layout_hint: str = "force"


class ExploreResponse(BaseModel):
    request: ExploreRequest
    graph: VizGraph
    traversal_ms: int
    cypher_used: str


class GraphOverview(BaseModel):
    graph: VizGraph
    stats: dict
    entity_types: dict[str, int]
    top_entities: list[VizNode]
