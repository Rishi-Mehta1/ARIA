"""Database and local storage initialization helpers for ARIA."""

from __future__ import annotations

from pathlib import Path

from neo4j import Driver, GraphDatabase
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from core.config import get_settings
from core.logger import get_logger

logger = get_logger(__name__)

_qdrant_client: QdrantClient | None = None
_neo4j_driver: Driver | None = None


def get_qdrant_client() -> QdrantClient | None:
    """Return a lazy singleton Qdrant client or None if connection setup fails."""
    global _qdrant_client

    if _qdrant_client is not None:
        return _qdrant_client

    try:
        settings = get_settings()
        _qdrant_client = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
        return _qdrant_client
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialize Qdrant client", extra={"error": str(exc)})
        return None


def init_qdrant_collections() -> None:
    """Ensure required Qdrant collections exist."""
    client = get_qdrant_client()
    if client is None:
        return

    try:
        settings = get_settings()
        collection_name = settings.QDRANT_COLLECTION_NAME
        existing = client.collection_exists(collection_name)
        if not existing:
            client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=384, distance=Distance.COSINE),
            )
            logger.info("Created Qdrant collection", extra={"collection": collection_name})
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialize Qdrant collections", extra={"error": str(exc)})


def get_neo4j_driver() -> Driver | None:
    """Return a lazy singleton Neo4j driver or None if connection setup fails."""
    global _neo4j_driver

    if _neo4j_driver is not None:
        return _neo4j_driver

    try:
        settings = get_settings()
        _neo4j_driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
        )
        return _neo4j_driver
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialize Neo4j driver", extra={"error": str(exc)})
        return None


def init_neo4j_constraints() -> None:
    """Ensure required Neo4j uniqueness constraints exist."""
    driver = get_neo4j_driver()
    if driver is None:
        return

    try:
        statements = [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (e:Entity) REQUIRE e.name IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Document) REQUIRE d.doc_id IS UNIQUE",
        ]
        with driver.session() as session:
            for statement in statements:
                session.run(statement)
        logger.info("Neo4j constraints initialized")
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialize Neo4j constraints", extra={"error": str(exc)})


def close_neo4j_driver() -> None:
    """Gracefully close the global Neo4j driver if initialized."""
    global _neo4j_driver

    if _neo4j_driver is None:
        return

    try:
        _neo4j_driver.close()
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to close Neo4j driver", extra={"error": str(exc)})
    finally:
        _neo4j_driver = None


def init_local_storage() -> None:
    """Ensure local storage folders exist for uploads and temporary files."""
    try:
        settings = get_settings()
        uploads_path = Path(settings.LOCAL_STORAGE_PATH)
        tmp_path = Path(settings.LOCAL_TMP_PATH)

        uploads_created = not uploads_path.exists()
        tmp_created = not tmp_path.exists()

        uploads_path.mkdir(parents=True, exist_ok=True)
        tmp_path.mkdir(parents=True, exist_ok=True)

        if uploads_created:
            logger.info("Created local uploads directory", extra={"path": str(uploads_path)})
        if tmp_created:
            logger.info("Created local tmp directory", extra={"path": str(tmp_path)})
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialize local storage", extra={"error": str(exc)})
