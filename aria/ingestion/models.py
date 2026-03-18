"""Ingestion domain models."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, HttpUrl


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class DocumentType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    URL = "url"


class DocumentRecord(BaseModel):
    doc_id: str
    filename: str
    doc_type: DocumentType
    status: DocumentStatus
    file_path: str | None
    source_url: str | None
    size_bytes: int | None
    created_at: datetime
    updated_at: datetime
    error: str | None = None
    metadata: dict = Field(default_factory=dict)


class UploadResponse(BaseModel):
    doc_id: str
    filename: str
    doc_type: DocumentType
    status: DocumentStatus
    message: str


class URLIngestRequest(BaseModel):
    url: HttpUrl
    metadata: dict = Field(default_factory=dict)


class DocumentStatusResponse(BaseModel):
    doc_id: str
    filename: str
    doc_type: DocumentType
    status: DocumentStatus
    source_url: str | None
    size_bytes: int | None
    created_at: datetime
    updated_at: datetime
    error: str | None
    total_chunks: int | None
    total_vectors: int | None
    entities_upserted: int | None
    relations_upserted: int | None
    pipeline_ms: int | None
    age_seconds: int
    is_queryable: bool


class DocumentListResponse(BaseModel):
    documents: list[DocumentStatusResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class IngestionSummary(BaseModel):
    total_documents: int
    by_status: dict[str, int]
    by_type: dict[str, int]
    total_chunks: int
    total_vectors: int
    total_entities: int
    total_relations: int
    storage_bytes: int


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
