"""In-memory document registry for ingestion tracking."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.config import get_settings
from core.database import get_qdrant_client
from core.logger import get_logger
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType, now_utc

logger = get_logger(__name__)


class DocumentRegistry:
    """Simple in-memory store keyed by document id."""

    def __init__(self) -> None:
        self._store: dict[str, DocumentRecord] = {}
        self._snapshot_path = self._resolve_snapshot_path()
        self._load_snapshot()
        self._recover_from_qdrant()
        self.persist()

    def _resolve_snapshot_path(self) -> Path:
        settings = get_settings()
        tmp_path = Path(settings.LOCAL_TMP_PATH)
        tmp_path.mkdir(parents=True, exist_ok=True)
        return tmp_path / "registry_snapshot.json"

    def _serialize_record(self, record: DocumentRecord) -> dict:
        return record.model_dump(mode="json")

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime:
        if not value:
            return now_utc()
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed

    def _load_snapshot(self) -> None:
        if not self._snapshot_path.exists():
            return

        try:
            raw = json.loads(self._snapshot_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return

            for item in raw:
                if not isinstance(item, dict) or not item.get("doc_id"):
                    continue
                record = DocumentRecord.model_validate(item)
                self._store[record.doc_id] = record

            logger.info(
                "Registry snapshot loaded",
                extra={"records": len(self._store), "path": str(self._snapshot_path)},
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed loading registry snapshot", extra={"error": str(exc)})

    @staticmethod
    def _to_doc_type(value: str | None) -> DocumentType:
        try:
            return DocumentType(str(value or "").lower())
        except Exception:  # noqa: BLE001
            return DocumentType.TXT

    def _recover_from_qdrant(self) -> None:
        client = get_qdrant_client()
        if client is None:
            return

        try:
            collection_name = get_settings().QDRANT_COLLECTION_NAME
            aggregated: dict[str, dict] = {}
            offset = None

            while True:
                points, offset = client.scroll(
                    collection_name=collection_name,
                    limit=256,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )

                for point in points:
                    payload = point.payload or {}
                    doc_id = payload.get("doc_id")
                    if not doc_id:
                        continue

                    entry = aggregated.setdefault(
                        str(doc_id),
                        {
                            "filename": payload.get("filename") or str(doc_id),
                            "doc_type": self._to_doc_type(payload.get("doc_type")),
                            "source_url": payload.get("source_url"),
                            "size_bytes": payload.get("file_size_bytes"),
                            "file_path": payload.get("source_path"),
                            "count": 0,
                        },
                    )
                    entry["count"] += 1

                if offset is None:
                    break

            recovered = 0
            now = now_utc()
            for doc_id, data in aggregated.items():
                if doc_id in self._store:
                    continue

                vector_count = int(data.get("count", 0))
                metadata = {
                    "pipeline_result": {
                        "total_chunks": vector_count,
                        "total_upserted": vector_count,
                        "total_vectors": vector_count,
                        "entities_upserted": 0,
                        "relations_upserted": 0,
                        "duration_ms": 0,
                    }
                }

                record = DocumentRecord(
                    doc_id=doc_id,
                    filename=str(data.get("filename") or doc_id),
                    doc_type=data["doc_type"],
                    status=DocumentStatus.COMPLETED,
                    file_path=data.get("file_path"),
                    source_url=data.get("source_url"),
                    size_bytes=int(data["size_bytes"]) if data.get("size_bytes") is not None else None,
                    created_at=now,
                    updated_at=now,
                    error=None,
                    metadata=metadata,
                )
                self._store[doc_id] = record
                recovered += 1

            if recovered:
                logger.info("Registry recovered from Qdrant", extra={"recovered": recovered})
        except Exception as exc:  # noqa: BLE001
            logger.warning("Registry recovery from Qdrant failed", extra={"error": str(exc)})

    def persist(self) -> None:
        try:
            serialized = [self._serialize_record(record) for record in self._store.values()]
            self._snapshot_path.write_text(
                json.dumps(serialized, indent=2),
                encoding="utf-8",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to persist registry snapshot", extra={"error": str(exc)})

    def register(self, record: DocumentRecord) -> DocumentRecord:
        self._store[record.doc_id] = record
        self.persist()
        return record

    def get(self, doc_id: str) -> DocumentRecord | None:
        return self._store.get(doc_id)

    def update_status(self, doc_id: str, status: DocumentStatus, error: str | None = None) -> None:
        record = self._store.get(doc_id)
        if record is None:
            return
        record.status = status
        record.error = error
        record.updated_at = now_utc()
        self.persist()

    def list_all(self) -> list[DocumentRecord]:
        return list(self._store.values())

    def get_paginated(
        self,
        page: int,
        page_size: int,
        status_filter: DocumentStatus | None,
        doc_type_filter: DocumentType | None,
    ) -> tuple[list[DocumentRecord], int]:
        records = list(self._store.values())

        if status_filter is not None:
            records = [record for record in records if record.status == status_filter]

        if doc_type_filter is not None:
            records = [record for record in records if record.doc_type == doc_type_filter]

        records.sort(key=lambda record: record.created_at, reverse=True)

        total = len(records)
        skip = (page - 1) * page_size
        paginated = records[skip : skip + page_size]
        return paginated, total

    def get_summary(self) -> dict:
        records = list(self._store.values())

        by_status: dict[str, int] = {}
        by_type: dict[str, int] = {}
        total_chunks = 0
        total_vectors = 0
        total_entities = 0
        total_relations = 0
        total_pipeline_ms = 0
        storage_bytes = 0

        for record in records:
            status_key = record.status.value
            type_key = record.doc_type.value
            by_status[status_key] = by_status.get(status_key, 0) + 1
            by_type[type_key] = by_type.get(type_key, 0) + 1

            if record.size_bytes:
                storage_bytes += record.size_bytes

            pipeline_result = record.metadata.get("pipeline_result") if record.metadata else None
            if isinstance(pipeline_result, dict):
                total_chunks += int(pipeline_result.get("total_chunks", 0) or 0)
                total_vectors += int(
                    pipeline_result.get("total_vectors", pipeline_result.get("total_upserted", 0)) or 0
                )
                total_entities += int(pipeline_result.get("entities_upserted", 0) or 0)
                total_relations += int(pipeline_result.get("relations_upserted", 0) or 0)
                total_pipeline_ms += int(
                    pipeline_result.get("pipeline_ms", pipeline_result.get("duration_ms", 0)) or 0
                )

        return {
            "total_documents": len(records),
            "by_status": by_status,
            "by_type": by_type,
            "total_chunks": total_chunks,
            "total_vectors": total_vectors,
            "total_entities": total_entities,
            "total_relations": total_relations,
            "storage_bytes": storage_bytes,
            "pipeline_ms": total_pipeline_ms,
        }


_registry: DocumentRegistry | None = None


def get_registry() -> DocumentRegistry:
    global _registry
    if _registry is None:
        _registry = DocumentRegistry()
    return _registry
