"""Application configuration and runtime validation for ARIA."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseModel):
    OPENROUTER_API_KEY: str
    OPENROUTER_BASE_URL: str
    OPENROUTER_MODEL: str
    OPENROUTER_REASONING_ENABLED: bool


class QdrantConfig(BaseModel):
    QDRANT_HOST: str
    QDRANT_PORT: int
    QDRANT_COLLECTION_NAME: str


class Neo4jConfig(BaseModel):
    NEO4J_URI: str
    NEO4J_USER: str
    NEO4J_PASSWORD: str


class EmbeddingConfig(BaseModel):
    EMBEDDING_MODEL_NAME: str
    VECTOR_SIZE: int = 384


class StorageConfig(BaseModel):
    LOCAL_STORAGE_PATH: str
    LOCAL_TMP_PATH: str


class AppConfig(BaseModel):
    APP_ENV: str
    LOG_LEVEL: str
    VERSION: str
    CORS_ALLOWED_ORIGINS: list[str]
    RERANKER_BACKEND: str
    MAX_CONTEXT_CHARS: int
    RERANKER_TOP_N: int
    SESSION_MAX_MESSAGES: int
    SESSION_MAX_TOKENS: int
    SESSION_TTL_SECONDS: int


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "openai/gpt-oss-120b:free"
    OPENROUTER_REASONING_ENABLED: bool = True

    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION_NAME: str = "aria_documents"

    NEO4J_URI: str = ""
    NEO4J_USER: str = ""
    NEO4J_PASSWORD: str = ""

    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_VECTOR_SIZE: int = 384

    LOCAL_STORAGE_PATH: str = "./storage/uploads"
    LOCAL_TMP_PATH: str = "./storage/tmp"

    APP_ENV: str = "development"
    LOG_LEVEL: str = Field(default="INFO")
    VERSION: str = "0.1.0"
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"

    RERANKER_BACKEND: str = "local"
    COHERE_API_KEY: str = ""
    MAX_CONTEXT_CHARS: int = 6000
    RERANKER_TOP_N: int = 5

    # Chat session memory
    SESSION_MAX_MESSAGES: int = 24
    SESSION_MAX_TOKENS: int = 6000
    SESSION_TTL_SECONDS: int = 86_400

    # Web search — both optional; tool returns graceful error if neither is set
    TAVILY_API_KEY: str | None = None
    SERPER_API_KEY: str | None = None

    # GitHub
    GITHUB_TOKEN: str | None = None       # Personal Access Token or fine-grained PAT
    GITHUB_API_BASE: str = "https://api.github.com"

    # Google OAuth2 — stored tokens (obtained via OAuth consent flow)
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URI: str | None = None   # default: http://localhost:8000/auth/google/callback
    GOOGLE_ACCESS_TOKEN: str | None = None   # short-lived, auto-refreshed
    GOOGLE_REFRESH_TOKEN: str | None = None  # long-lived, used to obtain new access tokens

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("OPENROUTER_API_KEY")
    @classmethod
    def validate_openrouter_api_key(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("OPENROUTER_API_KEY is not set")
        return value

    @field_validator("NEO4J_URI")
    @classmethod
    def validate_neo4j_uri(cls, value: str) -> str:
        valid_prefixes = ("neo4j+s://", "neo4j://", "bolt://")
        if not value.startswith(valid_prefixes):
            raise ValueError(
                "NEO4J_URI must start with neo4j+s://, neo4j://, or bolt://"
            )
        return value

    @field_validator("NEO4J_PASSWORD")
    @classmethod
    def validate_neo4j_password(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("NEO4J_PASSWORD is not set")
        return value

    @field_validator("QDRANT_PORT")
    @classmethod
    def validate_qdrant_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("QDRANT_PORT must be between 1 and 65535")
        return value

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = str(value).upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR"}
        if normalized not in allowed:
            raise ValueError("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR")
        return normalized

    @field_validator("APP_ENV", mode="before")
    @classmethod
    def normalize_app_env(cls, value: str) -> str:
        normalized = str(value).lower()
        allowed = {"development", "staging", "production"}
        if normalized not in allowed:
            raise ValueError("APP_ENV must be one of development, staging, production")
        return normalized

    @field_validator("RERANKER_BACKEND", mode="before")
    @classmethod
    def normalize_reranker_backend(cls, value: str) -> str:
        normalized = str(value).lower()
        allowed = {"local", "cohere", "none"}
        if normalized not in allowed:
            raise ValueError("RERANKER_BACKEND must be one of local, cohere, none")
        return normalized

    @field_validator("MAX_CONTEXT_CHARS")
    @classmethod
    def validate_max_context_chars(cls, value: int) -> int:
        if value < 500:
            raise ValueError("MAX_CONTEXT_CHARS must be >= 500")
        return value

    @field_validator("RERANKER_TOP_N")
    @classmethod
    def validate_reranker_top_n(cls, value: int) -> int:
        if value < 1 or value > 20:
            raise ValueError("RERANKER_TOP_N must be between 1 and 20")
        return value

    @field_validator("SESSION_MAX_MESSAGES")
    @classmethod
    def validate_session_max_messages(cls, value: int) -> int:
        if value < 1:
            raise ValueError("SESSION_MAX_MESSAGES must be >= 1")
        return value

    @field_validator("SESSION_MAX_TOKENS")
    @classmethod
    def validate_session_max_tokens(cls, value: int) -> int:
        if value < 256:
            raise ValueError("SESSION_MAX_TOKENS must be >= 256")
        return value

    @field_validator("SESSION_TTL_SECONDS")
    @classmethod
    def validate_session_ttl_seconds(cls, value: int) -> int:
        if value < 0:
            raise ValueError("SESSION_TTL_SECONDS must be >= 0")
        return value

    @computed_field
    @property
    def openrouter_base_url_with_model(self) -> str:
        return f"{self.OPENROUTER_BASE_URL} ({self.OPENROUTER_MODEL})"

    @computed_field
    @property
    def qdrant_url(self) -> str:
        return f"http://{self.QDRANT_HOST}:{self.QDRANT_PORT}"

    @computed_field
    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @computed_field
    @property
    def llm(self) -> LLMConfig:
        return LLMConfig(
            OPENROUTER_API_KEY=self.OPENROUTER_API_KEY,
            OPENROUTER_BASE_URL=self.OPENROUTER_BASE_URL,
            OPENROUTER_MODEL=self.OPENROUTER_MODEL,
            OPENROUTER_REASONING_ENABLED=self.OPENROUTER_REASONING_ENABLED,
        )

    @computed_field
    @property
    def qdrant(self) -> QdrantConfig:
        return QdrantConfig(
            QDRANT_HOST=self.QDRANT_HOST,
            QDRANT_PORT=self.QDRANT_PORT,
            QDRANT_COLLECTION_NAME=self.QDRANT_COLLECTION_NAME,
        )

    @computed_field
    @property
    def neo4j(self) -> Neo4jConfig:
        return Neo4jConfig(
            NEO4J_URI=self.NEO4J_URI,
            NEO4J_USER=self.NEO4J_USER,
            NEO4J_PASSWORD=self.NEO4J_PASSWORD,
        )

    @computed_field
    @property
    def embedding(self) -> EmbeddingConfig:
        return EmbeddingConfig(
            EMBEDDING_MODEL_NAME=self.EMBEDDING_MODEL_NAME,
            VECTOR_SIZE=self.EMBEDDING_VECTOR_SIZE,
        )

    @computed_field
    @property
    def storage(self) -> StorageConfig:
        return StorageConfig(
            LOCAL_STORAGE_PATH=self.LOCAL_STORAGE_PATH,
            LOCAL_TMP_PATH=self.LOCAL_TMP_PATH,
        )

    @computed_field
    @property
    def app(self) -> AppConfig:
        return AppConfig(
            APP_ENV=self.APP_ENV,
            LOG_LEVEL=self.LOG_LEVEL,
            VERSION=self.VERSION,
            CORS_ALLOWED_ORIGINS=self.cors_allowed_origins,
            RERANKER_BACKEND=self.RERANKER_BACKEND,
            MAX_CONTEXT_CHARS=self.MAX_CONTEXT_CHARS,
            RERANKER_TOP_N=self.RERANKER_TOP_N,
            SESSION_MAX_MESSAGES=self.SESSION_MAX_MESSAGES,
            SESSION_MAX_TOKENS=self.SESSION_MAX_TOKENS,
            SESSION_TTL_SECONDS=self.SESSION_TTL_SECONDS,
        )

    @computed_field
    @property
    def cors_allowed_origins(self) -> list[str]:
        origins = [item.strip() for item in self.CORS_ALLOWED_ORIGINS.split(",") if item.strip()]
        return origins or ["http://localhost:3000"]

    def validate_all_secrets(self) -> list[str]:
        """Validate required runtime secrets and return all failures at once."""
        issues: list[str] = []

        if not self.OPENROUTER_API_KEY.strip():
            issues.append("OPENROUTER_API_KEY is not set")

        if not self.NEO4J_URI.strip():
            issues.append("NEO4J_URI is not set")
        elif not self.NEO4J_URI.startswith(("neo4j+s://", "neo4j://", "bolt://")):
            issues.append("NEO4J_URI must start with neo4j+s://, neo4j://, or bolt://")

        if not self.NEO4J_USER.strip():
            issues.append("NEO4J_USER is not set")

        if not self.NEO4J_PASSWORD.strip():
            issues.append("NEO4J_PASSWORD is not set")

        if not 1 <= self.QDRANT_PORT <= 65535:
            issues.append("QDRANT_PORT must be between 1 and 65535")

        return issues


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance to avoid repeated env parsing."""
    return Settings()


class _SettingsProxy:
    """Backward-compatible lazy proxy for modules not yet migrated."""

    def __getattr__(self, item: str):
        return getattr(get_settings(), item)


settings = _SettingsProxy()
