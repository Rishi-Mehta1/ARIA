from __future__ import annotations

import pytest

from core.config import Settings, get_settings
from core.secrets import audit_secrets


def _set_valid_env(monkeypatch: pytest.MonkeyPatch) -> None:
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
    monkeypatch.setenv("LOCAL_STORAGE_PATH", "./storage/uploads")
    monkeypatch.setenv("LOCAL_TMP_PATH", "./storage/tmp")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LOG_LEVEL", "INFO")


def test_get_settings_returns_settings_with_expected_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    _set_valid_env(monkeypatch)

    settings = get_settings()

    assert isinstance(settings, Settings)
    assert settings.llm.OPENROUTER_API_KEY == "test-key"
    assert settings.qdrant.QDRANT_COLLECTION_NAME == "aria_documents"
    assert settings.neo4j.NEO4J_USER == "neo4j"
    assert settings.embedding.VECTOR_SIZE == 384
    assert settings.storage.LOCAL_STORAGE_PATH == "./storage/uploads"
    assert settings.app.VERSION == "0.1.0"


def test_get_settings_returns_cached_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    _set_valid_env(monkeypatch)

    first = get_settings()
    second = get_settings()

    assert first is second


def test_blank_openrouter_api_key_raises() -> None:
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY is not set"):
        Settings(
            _env_file=None,
            OPENROUTER_API_KEY="",
            NEO4J_URI="neo4j+s://example.databases.neo4j.io",
            NEO4J_USER="neo4j",
            NEO4J_PASSWORD="pass",
            QDRANT_PORT=6333,
        )


def test_invalid_neo4j_uri_raises() -> None:
    with pytest.raises(ValueError, match="NEO4J_URI must start"):
        Settings(
            _env_file=None,
            OPENROUTER_API_KEY="test-key",
            NEO4J_URI="https://invalid-uri",
            NEO4J_USER="neo4j",
            NEO4J_PASSWORD="pass",
            QDRANT_PORT=6333,
        )


def test_out_of_range_qdrant_port_raises() -> None:
    with pytest.raises(ValueError, match="QDRANT_PORT must be between 1 and 65535"):
        Settings(
            _env_file=None,
            OPENROUTER_API_KEY="test-key",
            NEO4J_URI="neo4j+s://example.databases.neo4j.io",
            NEO4J_USER="neo4j",
            NEO4J_PASSWORD="pass",
            QDRANT_PORT=70000,
        )


def test_log_level_is_coerced_to_uppercase() -> None:
    settings = Settings(
        _env_file=None,
        OPENROUTER_API_KEY="test-key",
        NEO4J_URI="neo4j+s://example.databases.neo4j.io",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="pass",
        QDRANT_PORT=6333,
        LOG_LEVEL="debug",
    )
    assert settings.LOG_LEVEL == "DEBUG"


def test_app_env_is_coerced_to_lowercase() -> None:
    settings = Settings(
        _env_file=None,
        OPENROUTER_API_KEY="test-key",
        NEO4J_URI="neo4j+s://example.databases.neo4j.io",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="pass",
        QDRANT_PORT=6333,
        APP_ENV="PRODUCTION",
    )
    assert settings.APP_ENV == "production"


def test_audit_secrets_passed_when_required_present(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    _set_valid_env(monkeypatch)

    result = audit_secrets()

    assert result["passed"] is True
    assert result["missing"] == []


def test_audit_secrets_failed_when_openrouter_key_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    _set_valid_env(monkeypatch)
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()

    result = audit_secrets()

    assert result["passed"] is False
    assert any("OPENROUTER_API_KEY" in msg for msg in result["missing"])


def test_computed_qdrant_url_format() -> None:
    settings = Settings(
        _env_file=None,
        OPENROUTER_API_KEY="test-key",
        NEO4J_URI="neo4j+s://example.databases.neo4j.io",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="pass",
        QDRANT_HOST="127.0.0.1",
        QDRANT_PORT=6333,
    )
    assert settings.qdrant_url == "http://127.0.0.1:6333"
