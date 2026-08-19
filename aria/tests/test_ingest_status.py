from __future__ import annotations

from datetime import timedelta
from typing import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.config import Settings, get_settings
from ingestion.models import DocumentRecord, DocumentStatus, DocumentType, now_utc
from ingestion.registry import get_registry
from main import app


def _set_valid_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
    monkeypatch.setenv("OPENROUTER_REASONING_ENABLED", "true")
    monkeypatch.setenv("QDRANT_HOST", "localhost")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    monkeypatch.setenv("QDRANT_COLLECTION_NAME", "aria_documents")
    monkeypatch.setenv("NEO4J_URI", "neo4j+s://example.databases.neo4j.io")
    monkeypatch.setenv("NEO4J_USER", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "pass")
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOCAL_TMP_PATH", str(tmp_path / "tmp"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    get_settings.cache_clear()


def _make_record(
    *,
    doc_id: str,
    filename: str,
    doc_type: DocumentType,
    status: DocumentStatus,
    created_at=None,
    metadata: dict | None = None,
    size_bytes: int | None = None,
) -> DocumentRecord:
    created = created_at or now_utc()
    return DocumentRecord(
        doc_id=doc_id,
        filename=filename,
        doc_type=doc_type,
        status=status,
        file_path=str(Path("storage") / doc_id / filename),
        source_url="https://example.com/source" if doc_type == DocumentType.URL else None,
        size_bytes=size_bytes,
        created_at=created,
        updated_at=created,
        metadata=metadata or {},
    )


@pytest.fixture(autouse=True)
def clear_registry() -> None:
    registry = get_registry()
    registry._store.clear()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    _set_valid_env(monkeypatch, tmp_path)
    with TestClient(app) as sync_client:
        yield sync_client


def test_status_returns_404_for_unknown_doc(client: TestClient) -> None:
    response = client.get(f"/api/v1/ingest/status/{uuid4()}")
    assert response.status_code == 404


def test_status_pending_after_upload(client: TestClient) -> None:
    files = {"file": ("status.pdf", b"%PDF-1.4 sample", "application/pdf")}
    upload_response = client.post("/api/v1/ingest/upload", files=files)
    assert upload_response.status_code == 200

    doc_id = upload_response.json()["doc_id"]
    status_response = client.get(f"/api/v1/ingest/status/{doc_id}")
    assert status_response.status_code == 200

    payload = status_response.json()
    assert payload["status"] == "pending"
    assert payload["is_queryable"] is False


def test_status_has_pipeline_fields_after_completion(client: TestClient) -> None:
    doc_id = str(uuid4())
    record = _make_record(
        doc_id=doc_id,
        filename="completed.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.COMPLETED,
        metadata={
            "pipeline_result": {
                "total_chunks": 4,
                "total_upserted": 4,
                "entities_upserted": 6,
                "relations_upserted": 5,
                "duration_ms": 900,
            }
        },
    )
    get_registry().register(record)

    response = client.get(f"/api/v1/ingest/status/{doc_id}")
    assert response.status_code == 200
    payload = response.json()

    assert payload["total_chunks"] == 4
    assert payload["total_vectors"] == 4
    assert payload["entities_upserted"] == 6
    assert payload["relations_upserted"] == 5
    assert payload["pipeline_ms"] == 900


def test_status_age_seconds_positive(client: TestClient) -> None:
    doc_id = str(uuid4())
    created_at = now_utc() - timedelta(seconds=3)
    get_registry().register(
        _make_record(
            doc_id=doc_id,
            filename="age.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.PENDING,
            created_at=created_at,
        )
    )

    response = client.get(f"/api/v1/ingest/status/{doc_id}")
    assert response.status_code == 200
    assert response.json()["age_seconds"] >= 0


def test_list_returns_pagination_fields(client: TestClient) -> None:
    doc_id = str(uuid4())
    get_registry().register(
        _make_record(
            doc_id=doc_id,
            filename="one.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.PENDING,
        )
    )

    response = client.get("/api/v1/ingest/?page=1&page_size=10")
    assert response.status_code == 200

    payload = response.json()
    assert "total" in payload
    assert "page" in payload
    assert "page_size" in payload
    assert "total_pages" in payload


def test_list_page_size_limit(client: TestClient) -> None:
    response = client.get("/api/v1/ingest/?page=1&page_size=100")
    assert response.status_code == 400


def test_list_filter_by_status(client: TestClient) -> None:
    registry = get_registry()
    for idx in range(2):
        registry.register(
            _make_record(
                doc_id=str(uuid4()),
                filename=f"completed-{idx}.txt",
                doc_type=DocumentType.TXT,
                status=DocumentStatus.COMPLETED,
            )
        )
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="pending.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.PENDING,
        )
    )

    response = client.get("/api/v1/ingest/?status=completed")
    assert response.status_code == 200

    payload = response.json()
    assert payload["total"] == 2
    assert all(document["status"] == "completed" for document in payload["documents"])


def test_list_filter_by_doc_type(client: TestClient) -> None:
    registry = get_registry()
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="one.pdf",
            doc_type=DocumentType.PDF,
            status=DocumentStatus.PENDING,
        )
    )
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="two.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.PENDING,
        )
    )

    response = client.get("/api/v1/ingest/?doc_type=pdf")
    assert response.status_code == 200

    payload = response.json()
    assert payload["total"] == 1
    assert len(payload["documents"]) == 1
    assert payload["documents"][0]["doc_type"] == "pdf"


def test_list_sorted_newest_first(client: TestClient) -> None:
    registry = get_registry()
    now = now_utc()
    oldest = _make_record(
        doc_id="doc-old",
        filename="old.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.PENDING,
        created_at=now - timedelta(hours=2),
    )
    middle = _make_record(
        doc_id="doc-mid",
        filename="mid.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.PENDING,
        created_at=now - timedelta(hours=1),
    )
    newest = _make_record(
        doc_id="doc-new",
        filename="new.txt",
        doc_type=DocumentType.TXT,
        status=DocumentStatus.PENDING,
        created_at=now,
    )
    registry.register(oldest)
    registry.register(middle)
    registry.register(newest)

    response = client.get("/api/v1/ingest/?page=1&page_size=10")
    assert response.status_code == 200

    docs = response.json()["documents"]
    assert [doc["doc_id"] for doc in docs] == ["doc-new", "doc-mid", "doc-old"]


def test_summary_counts_correct(client: TestClient) -> None:
    registry = get_registry()
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="c1.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.COMPLETED,
        )
    )
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="c2.pdf",
            doc_type=DocumentType.PDF,
            status=DocumentStatus.COMPLETED,
        )
    )
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="f1.docx",
            doc_type=DocumentType.DOCX,
            status=DocumentStatus.FAILED,
        )
    )

    response = client.get("/api/v1/ingest/summary")
    assert response.status_code == 200

    payload = response.json()
    assert payload["total_documents"] == 3
    assert payload["by_status"]["completed"] == 2
    assert payload["by_status"]["failed"] == 1


def test_summary_totals_aggregate(client: TestClient) -> None:
    registry = get_registry()
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="a.txt",
            doc_type=DocumentType.TXT,
            status=DocumentStatus.COMPLETED,
            metadata={
                "pipeline_result": {
                    "total_chunks": 3,
                    "total_upserted": 3,
                    "entities_upserted": 2,
                    "relations_upserted": 1,
                    "duration_ms": 500,
                }
            },
            size_bytes=100,
        )
    )
    registry.register(
        _make_record(
            doc_id=str(uuid4()),
            filename="b.pdf",
            doc_type=DocumentType.PDF,
            status=DocumentStatus.COMPLETED,
            metadata={
                "pipeline_result": {
                    "total_chunks": 4,
                    "total_upserted": 4,
                    "entities_upserted": 5,
                    "relations_upserted": 3,
                    "duration_ms": 700,
                }
            },
            size_bytes=200,
        )
    )

    response = client.get("/api/v1/ingest/summary")
    assert response.status_code == 200

    payload = response.json()
    assert payload["total_chunks"] == 7
    assert payload["total_vectors"] == 7
    assert payload["total_entities"] == 7
    assert payload["total_relations"] == 4
    assert payload["storage_bytes"] == 300


def test_summary_route_not_shadowed_by_doc_id_route(client: TestClient) -> None:
    response = client.get("/api/v1/ingest/summary")
    assert response.status_code == 200
