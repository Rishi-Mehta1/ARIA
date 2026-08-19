from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import Settings, get_settings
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


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    _set_valid_env(monkeypatch, tmp_path)
    with TestClient(app) as sync_client:
        yield sync_client


def test_upload_pdf_success(client: TestClient) -> None:
    files = {"file": ("sample.pdf", b"%PDF-1.4 sample", "application/pdf")}
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 200
    payload = response.json()
    assert payload["doc_id"]
    assert payload["status"] == "pending"
    assert payload["doc_type"] == "pdf"


def test_upload_docx_success(client: TestClient) -> None:
    files = {
        "file": (
            "sample.docx",
            b"PK\x03\x04 docx-content",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    }
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 200
    payload = response.json()
    assert payload["doc_id"]
    assert payload["status"] == "pending"
    assert payload["doc_type"] == "docx"


def test_upload_txt_success(client: TestClient) -> None:
    files = {"file": ("sample.txt", b"hello world", "text/plain")}
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 200
    payload = response.json()
    assert payload["doc_id"]
    assert payload["status"] == "pending"
    assert payload["doc_type"] == "txt"


def test_upload_invalid_extension(client: TestClient) -> None:
    files = {"file": ("sample.jpg", b"jpeg-data", "image/jpeg")}
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 400


def test_upload_exceeds_size_limit(client: TestClient) -> None:
    oversized = b"a" * (50 * 1024 * 1024 + 1)
    files = {"file": ("too_big.pdf", oversized, "application/pdf")}
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 400


def test_upload_url_success(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ingest/upload-url",
        json={"url": "https://example.com/page", "metadata": {"source": "test"}},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["doc_type"] == "url"
    assert payload["status"] == "pending"


def test_upload_url_invalid_scheme(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ingest/upload-url",
        json={"url": "ftp://example.com/page", "metadata": {}},
    )

    assert response.status_code == 400


def test_uploaded_file_saved_to_disk(client: TestClient, tmp_path: Path) -> None:
    files = {"file": ("saved.pdf", b"%PDF-1.4 saved", "application/pdf")}
    response = client.post("/api/v1/ingest/upload", files=files)

    assert response.status_code == 200
    payload = response.json()
    file_path = tmp_path / "uploads" / payload["doc_id"] / "saved.pdf"
    assert file_path.exists()
