"""Ingestion domain models."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                "filename": "architecture-notes.txt",
                "doc_type": "txt",
                "status": "completed",
                "file_path": "storage/uploads/cb49ef2a-b6d5-463d-877b-5c2851f499a9/architecture-notes.txt",
                "source_url": None,
                "size_bytes": 4312,
                "created_at": "2026-04-05T09:00:00Z",
                "updated_at": "2026-04-05T09:02:00Z",
                "error": None,
                "metadata": {"source": "manual-upload"},
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                "filename": "architecture-notes.txt",
                "doc_type": "txt",
                "status": "pending",
                "message": "File uploaded and registered successfully",
            }
        }
    )

    doc_id: str
    filename: str
    doc_type: DocumentType
    status: DocumentStatus
    message: str


class URLIngestRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "url": "https://example.com/migration-notes",
                "metadata": {"source": "web", "team": "platform"},
            }
        }
    )

    url: str = Field(min_length=1)
    metadata: dict = Field(default_factory=dict)


class DocumentStatusResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                "filename": "architecture-notes.txt",
                "doc_type": "txt",
                "status": "completed",
                "source_url": None,
                "size_bytes": 4312,
                "created_at": "2026-04-05T09:00:00Z",
                "updated_at": "2026-04-05T09:02:00Z",
                "error": None,
                "total_chunks": 18,
                "total_vectors": 18,
                "entities_upserted": 12,
                "relations_upserted": 8,
                "pipeline_ms": 2410,
                "age_seconds": 120,
                "is_queryable": True,
            }
        }
    )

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
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "documents": [
                    {
                        "doc_id": "cb49ef2a-b6d5-463d-877b-5c2851f499a9",
                        "filename": "architecture-notes.txt",
                        "doc_type": "txt",
                        "status": "completed",
                        "source_url": None,
                        "size_bytes": 4312,
                        "created_at": "2026-04-05T09:00:00Z",
                        "updated_at": "2026-04-05T09:02:00Z",
                        "error": None,
                        "total_chunks": 18,
                        "total_vectors": 18,
                        "entities_upserted": 12,
                        "relations_upserted": 8,
                        "pipeline_ms": 2410,
                        "age_seconds": 120,
                        "is_queryable": True,
                    }
                ],
                "total": 1,
                "page": 1,
                "page_size": 10,
                "total_pages": 1,
            }
        }
    )

    documents: list[DocumentStatusResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class IngestionSummary(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "total_documents": 14,
                "by_status": {"pending": 1, "processing": 0, "completed": 12, "failed": 1},
                "by_type": {"pdf": 4, "docx": 2, "txt": 7, "url": 1},
                "total_chunks": 520,
                "total_vectors": 520,
                "total_entities": 186,
                "total_relations": 132,
                "storage_bytes": 1284354,
            }
        }
    )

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
