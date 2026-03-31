"""FastAPI entrypoint for ARIA backend."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.middleware import RequestLoggingMiddleware
from api.routes import api_router
from core.config import get_settings
from core.database import (
    close_neo4j_driver,
    get_neo4j_driver,
    get_qdrant_client,
    init_local_storage,
    init_neo4j_constraints,
    init_qdrant_collections,
)
from core.llm import get_embeddings
from core.logger import get_logger
from core.secrets import audit_secrets
from rag.bm25_index import get_bm25_index

logger = get_logger(__name__)
SERVICE_STATUS: dict[str, str] = {"qdrant": "unreachable", "neo4j": "unreachable"}


def ping_services() -> None:
    """Ping dependent services and cache their connectivity state."""
    global SERVICE_STATUS

    qdrant_status = "unreachable"
    neo4j_status = "unreachable"

    try:
        qdrant_client = get_qdrant_client()
        if qdrant_client is None:
            raise RuntimeError("Qdrant client is unavailable")
        qdrant_client.get_collections()
        qdrant_status = "connected"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Qdrant connectivity check failed", extra={"error": str(exc)})

    try:
        driver = get_neo4j_driver()
        if driver is None:
            raise RuntimeError("Neo4j driver is unavailable")
        driver.verify_connectivity()
        neo4j_status = "connected"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Neo4j connectivity check failed", extra={"error": str(exc)})

    SERVICE_STATUS = {"qdrant": qdrant_status, "neo4j": neo4j_status}


@asynccontextmanager
async def lifespan(_: FastAPI):
    audit = audit_secrets()
    if not audit["passed"]:
        for error in audit["missing"]:
            logger.error(f"Secret validation failed: {error}")
        raise RuntimeError("ARIA cannot start: missing or invalid secrets. See logs above.")
    for warning in audit["warnings"]:
        logger.warning(f"Config warning: {warning}")

    settings = get_settings()
    logger.info("ARIA API started", extra={"env": settings.APP_ENV})
    init_local_storage()
    init_qdrant_collections()
    init_neo4j_constraints()
    bm25_recovered = get_bm25_index().recover_from_qdrant()
    if bm25_recovered:
        logger.info("BM25 index recovered from Qdrant", extra={"recovered_chunks": bm25_recovered})
    try:
        get_embeddings()
    except Exception as emb_err:
        logger.warning(
            "Embedding model not loaded at startup — will retry lazily on first query",
            extra={"error": str(emb_err)},
        )
    ping_services()

    # Register MCP tools (idempotent — safe for repeated lifespan calls in tests)
    from tools.registry import get_registry
    from tools.example_tool import EchoTool
    from tools.web_search import WebSearchTool
    from tools.gmail_tool import GmailTool
    from tools.calendar_tool import GoogleCalendarTool
    from tools.github_tool import GitHubTool
    registry = get_registry()
    for tool in [EchoTool(), WebSearchTool(), GmailTool(), GoogleCalendarTool(), GitHubTool()]:
        if not registry.is_registered(tool.name):
            registry.register(tool)
    logger.info("Tool registry initialized", extra={"tool_count": registry.tool_count})

    # Initialize agent singleton
    from agent.core import get_agent
    agent = get_agent()
    logger.info("ARIA agent initialized", extra={"tool_count": registry.tool_count})

    yield
    close_neo4j_driver()
    logger.info("ARIA API shutting down")


app = FastAPI(
    title="ARIA API",
    description="Agentic Research & Intelligence Assistant",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

if os.getenv("APP_ENV", "development").lower() == "development":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.add_middleware(RequestLoggingMiddleware)


@app.get("/health", tags=["system"])
async def health() -> dict[str, object]:
    settings = get_settings()
    return {
        "status": "ok",
        "env": settings.APP_ENV,
        "version": settings.VERSION,
        "embedding_model": settings.EMBEDDING_MODEL_NAME,
        "llm_model": settings.OPENROUTER_MODEL,
        "services": SERVICE_STATUS,
    }


app.include_router(api_router, prefix="/api/v1")

