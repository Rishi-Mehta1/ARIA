"""Graph domain models for entity and relation extraction."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel


class EntityType(str, Enum):
    PERSON = "PERSON"
    ORGANIZATION = "ORGANIZATION"
    LOCATION = "LOCATION"
    CONCEPT = "CONCEPT"
    EVENT = "EVENT"
    PRODUCT = "PRODUCT"
    TECHNOLOGY = "TECHNOLOGY"
    OTHER = "OTHER"


class Entity(BaseModel):
    name: str
    entity_type: EntityType
    description: str | None = None


class Relation(BaseModel):
    source: Entity
    relation: str
    target: Entity
    context: str | None = None
    chunk_id: str
    doc_id: str
    confidence: float = 1.0


class ExtractionResult(BaseModel):
    doc_id: str
    chunk_id: str
    entities: list[Entity]
    relations: list[Relation]
    extraction_ms: int
    llm_model: str


class GraphQueryError(Exception):
    def __init__(self, operation: str, reason: str):
        super().__init__(f"Graph query failed [{operation}]: {reason}")
        self.operation = operation
        self.reason = reason
