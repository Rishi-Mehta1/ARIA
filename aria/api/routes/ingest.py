"""Ingestion endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from math import ceil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Body, File, Form, HTTPException, Query, UploadFile

from core.logger import get_logger
from graph.neo4j_store import get_neo4j_store
from rag.bm25_index import get_bm25_index
from ingestion.extractors import ExtractionError
from ingestion.models import (
    DocumentRecord,
    DocumentListResponse,
    DocumentStatus,
    DocumentStatusResponse,
    DocumentType,
    IngestionSummary,
    URLIngestRequest,
    UploadResponse,
    now_utc,
)
from ingestion.pipeline import PipelineResult, get_pipeline
from ingestion.registry import get_registry
from ingestion.storage import delete_upload, save_upload
from ingestion.validators import validate_uploaded_file, validate_url
from rag.vector_store import get_vector_store

router = APIRouter(prefix="/ingest", tags=["Ingestion"])
logger = get_logger(__name__)


def _doc_type_from_filename(filename: str) -> DocumentType:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return DocumentType.PDF
    if suffix == ".docx":
        return DocumentType.DOCX
    if suffix == ".txt":
        return DocumentType.TXT
    raise HTTPException(status_code=400, detail=f"Unsupported file extension: {suffix}")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_status_response(record: DocumentRecord) -> DocumentStatusResponse:
    pipeline_result = record.metadata.get("pipeline_result") if record.metadata else None
    pipeline_result = pipeline_result if isinstance(pipeline_result, dict) else {}

    age_delta = datetime.now(timezone.utc) - _to_utc(record.created_at)
    age_seconds = max(0, int(age_delta.total_seconds()))

    total_vectors = pipeline_result.get("total_vectors", pipeline_result.get("total_upserted"))
    pipeline_ms = pipeline_result.get("pipeline_ms", pipeline_result.get("duration_ms"))

    return DocumentStatusResponse(
        doc_id=record.doc_id,
        filename=record.filename,
        doc_type=record.doc_type,
        status=record.status,
        source_url=record.source_url,
        size_bytes=record.size_bytes,
        created_at=record.created_at,
        updated_at=record.updated_at,
        error=record.error,
        total_chunks=pipeline_result.get("total_chunks"),
        total_vectors=total_vectors,
        entities_upserted=pipeline_result.get("entities_upserted"),
        relations_upserted=pipeline_result.get("relations_upserted"),
        pipeline_ms=pipeline_ms,
        age_seconds=age_seconds,
        is_queryable=record.status == DocumentStatus.COMPLETED,
    )


@router.post("/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = File(..., description="Supported extensions: .pdf, .docx, .txt"),
    metadata: str | None = Form(default=None, description="Optional JSON object encoded as a string"),
) -> UploadResponse:
    await validate_uploaded_file(file)

    parsed_metadata: dict = {}
    if metadata:
        try:
            loaded = json.loads(metadata)
            if not isinstance(loaded, dict):
                raise ValueError("metadata must be a JSON object")
            parsed_metadata = loaded
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"Invalid metadata JSON: {exc}") from exc

    doc_id = str(uuid4())
    file_path: str | None = None

    try:
        doc_type = _doc_type_from_filename(file.filename or "")
        file_path, size_bytes = await save_upload(file, doc_id)
        now = now_utc()
        record = DocumentRecord(
            doc_id=doc_id,
            filename=file.filename or "",
            doc_type=doc_type,
            status=DocumentStatus.PENDING,
            file_path=file_path,
            source_url=None,
            size_bytes=size_bytes,
            created_at=now,
            updated_at=now,
            metadata=parsed_metadata,
        )
        get_registry().register(record)

        return UploadResponse(
            doc_id=record.doc_id,
            filename=record.filename,
            doc_type=record.doc_type,
            status=record.status,
            message="File uploaded and registered successfully",
        )
    except Exception:
        if file_path is not None:
            delete_upload(doc_id)
        raise


@router.post("/upload-url", response_model=UploadResponse)
async def upload_url(
    request: URLIngestRequest = Body(
        ...,
        description="URL ingestion payload",
        examples={
            "website": {
                "summary": "Ingest a public article URL",
                "value": {
                    "url": "https://example.com/migration-notes",
                    "metadata": {"source": "web", "team": "platform"},
                },
            }
        },
    )
) -> UploadResponse:
    validate_url(str(request.url))

    doc_id = str(uuid4())
    now = now_utc()
    record = DocumentRecord(
        doc_id=doc_id,
        filename=str(request.url),
        doc_type=DocumentType.URL,
        status=DocumentStatus.PENDING,
        file_path=None,
        source_url=str(request.url),
        size_bytes=None,
        created_at=now,
        updated_at=now,
        metadata=request.metadata,
    )
    get_registry().register(record)

    return UploadResponse(
        doc_id=record.doc_id,
        filename=record.filename,
        doc_type=record.doc_type,
        status=record.status,
        message="URL registered successfully",
    )


async def _run_processing(doc_id: str) -> None:
    registry = get_registry()
    doc = registry.get(doc_id)
    if doc is None:
        return

    try:
        pipeline = get_pipeline()
        result = await pipeline.run(doc, registry)
        doc.metadata = doc.metadata or {}
        doc.metadata["pipeline_result"] = result.model_dump(mode="json")
        registry.persist()
    except ExtractionError as exc:
        logger.error("Background extraction failed", extra={"doc_id": doc_id, "error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        registry.update_status(doc_id, DocumentStatus.FAILED, error=str(exc))
        logger.error("Background processing failed", extra={"doc_id": doc_id, "error": str(exc)})


@router.post("/process/{doc_id}", response_model=PipelineResult)
async def process_document(doc_id: str, background_tasks: BackgroundTasks) -> PipelineResult:
    registry = get_registry()
    doc = registry.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    if doc.status in {DocumentStatus.PROCESSING, DocumentStatus.COMPLETED}:
        raise HTTPException(status_code=400, detail="Document is already processing or completed")

    registry.update_status(doc_id, DocumentStatus.PROCESSING, error=None)
    background_tasks.add_task(_run_processing, doc_id)
    return PipelineResult(
        doc_id=doc_id,
        total_chunks=0,
        total_upserted=0,
        entities_upserted=0,
        relations_upserted=0,
        status=DocumentStatus.PROCESSING,
        duration_ms=0,
    )


@router.get("/status/{doc_id}", response_model=DocumentStatusResponse)
async def get_ingestion_status(doc_id: str) -> DocumentStatusResponse:
    registry = get_registry()
    doc = registry.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return _to_status_response(doc)


@router.get("/", response_model=DocumentListResponse)
async def list_documents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1),
    status: DocumentStatus | None = None,
    doc_type: DocumentType | None = None,
) -> DocumentListResponse:
    if page_size > 50:
        raise HTTPException(status_code=400, detail="page_size cannot exceed 50")

    records, total = get_registry().get_paginated(page, page_size, status, doc_type)
    total_pages = ceil(total / page_size) if total > 0 else 0

    return DocumentListResponse(
        documents=[_to_status_response(record) for record in records],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/summary", response_model=IngestionSummary)
async def get_ingestion_summary() -> IngestionSummary:
    raw_summary = get_registry().get_summary()
    return IngestionSummary(
        total_documents=raw_summary.get("total_documents", 0),
        by_status=raw_summary.get("by_status", {}),
        by_type=raw_summary.get("by_type", {}),
        total_chunks=raw_summary.get("total_chunks", 0),
        total_vectors=raw_summary.get("total_vectors", 0),
        total_entities=raw_summary.get("total_entities", 0),
        total_relations=raw_summary.get("total_relations", 0),
        storage_bytes=raw_summary.get("storage_bytes", 0),
    )


@router.delete("/{doc_id}")
async def delete_document(doc_id: str) -> dict[str, str]:
    registry = get_registry()
    doc = registry.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    neo4j_store = get_neo4j_store()
    neo4j_store.delete_document_graph(doc_id)

    vector_store = get_vector_store()
    vector_store.delete_by_doc_id(doc_id)
    get_bm25_index().remove_by_doc_id(doc_id)
    delete_upload(doc_id)
    registry.update_status(doc_id, DocumentStatus.FAILED, error="Deleted by user")
    return {"doc_id": doc_id, "message": "Document deleted"}
