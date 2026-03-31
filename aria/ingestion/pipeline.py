"""Ingestion pipeline orchestration: extraction then chunking."""

from __future__ import annotations

import asyncio
import time
from pydantic import BaseModel

from core.logger import get_logger
from rag.bm25_index import get_bm25_index
from graph.extractor import get_graph_extractor
from graph.neo4j_store import get_neo4j_store
from ingestion.chunker import ChunkConfig, DocumentChunk, RecursiveChunker
from ingestion.extractors import ExtractionError, URLExtractor, get_extractor
from ingestion.models import DocumentStatus
from ingestion.registry import DocumentRegistry
from rag.embedder import get_embedder
from rag.vector_store import get_vector_store

logger = get_logger(__name__)


class PipelineResult(BaseModel):
    doc_id: str
    total_chunks: int
    total_upserted: int
    entities_upserted: int
    relations_upserted: int
    status: DocumentStatus
    duration_ms: int


class IngestionPipeline:
    def __init__(self, chunk_config: ChunkConfig = ChunkConfig()):
        self.chunk_config = chunk_config
        self.chunker = RecursiveChunker()

    async def run_extraction_and_chunking(
        self,
        doc_record,
        registry: DocumentRegistry,
    ) -> list[DocumentChunk]:
        registry.update_status(doc_record.doc_id, DocumentStatus.PROCESSING, error=None)

        try:
            extractor = get_extractor(doc_record.doc_type)
            if doc_record.doc_type.value == "url":
                if not isinstance(extractor, URLExtractor):
                    raise TypeError(
                        f"Expected URLExtractor for URL doc type, got {type(extractor).__name__}"
                    )
                extracted = await extractor.extract_async(str(doc_record.source_url))
            else:
                loop = asyncio.get_running_loop()
                extracted = await loop.run_in_executor(None, extractor.extract, str(doc_record.file_path))

            extracted.doc_id = doc_record.doc_id
            chunks = self.chunker.chunk(extracted, doc_record, self.chunk_config)
            registry.update_status(doc_record.doc_id, DocumentStatus.PROCESSING, error=None)
            return chunks
        except ExtractionError as exc:
            registry.update_status(doc_record.doc_id, DocumentStatus.FAILED, error=str(exc))
            logger.error("Extraction failed", extra={"doc_id": doc_record.doc_id, "error": str(exc)})
            raise

    async def run(
        self,
        doc_record,
        registry: DocumentRegistry,
    ) -> PipelineResult:
        start = time.perf_counter()
        try:
            chunks = await self.run_extraction_and_chunking(doc_record, registry)

            bm25_index = get_bm25_index()
            bm25_index.add_chunks(chunks)

            embedder = get_embedder()
            chunk_vector_pairs = embedder.embed_chunks(chunks)

            vector_store = get_vector_store()
            upsert_result = vector_store.upsert_chunks(chunk_vector_pairs)

            neo4j_store = get_neo4j_store()
            neo4j_store.upsert_document_node(doc_record)

            extractor = get_graph_extractor()
            extraction_results = await extractor.extract_from_chunks(chunks)
            graph_stats = neo4j_store.upsert_entities_and_relations(extraction_results)

            logger.info(
                "Graph extraction complete",
                extra={
                    "doc_id": doc_record.doc_id,
                    "entities": graph_stats.entities_upserted,
                    "relations": graph_stats.relations_upserted,
                },
            )

            registry.update_status(doc_record.doc_id, DocumentStatus.COMPLETED, error=None)

            total_ms = int((time.perf_counter() - start) * 1000)
            result = PipelineResult(
                doc_id=doc_record.doc_id,
                total_chunks=len(chunks),
                total_upserted=upsert_result.total_upserted,
                entities_upserted=graph_stats.entities_upserted,
                relations_upserted=graph_stats.relations_upserted,
                status=DocumentStatus.COMPLETED,
                duration_ms=total_ms,
            )
            logger.info(
                "Ingestion pipeline completed",
                extra={
                    "doc_id": result.doc_id,
                    "total_chunks": result.total_chunks,
                    "total_upserted": result.total_upserted,
                    "entities_upserted": result.entities_upserted,
                    "relations_upserted": result.relations_upserted,
                    "total_ms": result.duration_ms,
                },
            )
            return result
        except Exception as exc:  # noqa: BLE001
            registry.update_status(doc_record.doc_id, DocumentStatus.FAILED, error=str(exc))
            raise


_pipeline: IngestionPipeline | None = None


def get_pipeline() -> IngestionPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = IngestionPipeline()
    return _pipeline
