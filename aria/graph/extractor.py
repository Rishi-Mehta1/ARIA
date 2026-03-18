"""LLM-based entity and relationship extraction for graph construction."""

from __future__ import annotations

import asyncio
import json
import time

from core.llm import LLMClient
from core.logger import get_logger
from graph.models import Entity, EntityType, ExtractionResult, Relation
from ingestion.chunker import DocumentChunk

logger = get_logger(__name__)

EXTRACTION_SYSTEM_PROMPT = """You are an expert knowledge graph builder. Given a text chunk, extract all named entities
and the relationships between them.

Return ONLY a JSON object in this exact structure — no explanation, no markdown, no preamble:
{
  \"entities\": [
    {\"name\": \"string\", \"entity_type\": \"PERSON|ORGANIZATION|LOCATION|CONCEPT|EVENT|PRODUCT|TECHNOLOGY|OTHER\", \"description\": \"brief one-line description or null\"}
  ],
  \"relations\": [
    {\"source\": \"entity name\", \"relation\": \"RELATION_TYPE\", \"target\": \"entity name\", \"context\": \"the sentence this came from\"}
  ]
}

Rules:
- Entity names must be normalized: stripped of articles, title-cased (e.g. \"the OpenAI company\" → \"OpenAI\")
- Relation types must be uppercase with underscores (e.g. \"FOUNDED_BY\", \"LOCATED_IN\", \"PART_OF\", \"WORKS_FOR\", \"CREATED\", \"USES\")
- Only extract relations where BOTH entities appear in the entities list
- If no entities or relations are found return {\"entities\": [], \"relations\": []}
- Maximum 20 entities and 30 relations per chunk"""


class GraphExtractor:
    def __init__(self) -> None:
        self.llm_client = LLMClient()

    async def _call_llm(self, messages: list[dict[str, str]]) -> dict:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.llm_client.chat(messages, reasoning_enabled=False),
        )

    @staticmethod
    def _empty_result(chunk: DocumentChunk, model: str, extraction_ms: int = 0) -> ExtractionResult:
        return ExtractionResult(
            doc_id=chunk.doc_id,
            chunk_id=chunk.chunk_id,
            entities=[],
            relations=[],
            extraction_ms=extraction_ms,
            llm_model=model,
        )

    @staticmethod
    def _normalize_name(value: str) -> str:
        return value.strip().title()

    @staticmethod
    def _normalize_relation(value: str) -> str:
        return "_".join(value.strip().upper().split())

    def _parse_entities(self, payload: dict) -> list[Entity]:
        raw_entities = payload.get("entities", [])[:20]
        dedup: dict[str, Entity] = {}
        for raw in raw_entities:
            if not isinstance(raw, dict):
                continue

            name = self._normalize_name(str(raw.get("name", "")))
            if not name:
                continue

            entity_type_raw = str(raw.get("entity_type", "OTHER")).strip().upper()
            try:
                entity_type = EntityType(entity_type_raw)
            except ValueError:
                entity_type = EntityType.OTHER

            description_value = raw.get("description")
            description = str(description_value).strip() if description_value else None
            key = f"{name}::{entity_type.value}"
            dedup[key] = Entity(name=name, entity_type=entity_type, description=description)

        return list(dedup.values())

    def _parse_relations(self, payload: dict, entities: list[Entity], chunk: DocumentChunk) -> list[Relation]:
        raw_relations = payload.get("relations", [])[:30]
        entity_map: dict[str, Entity] = {e.name.lower(): e for e in entities}
        dedup: set[tuple[str, str, str, str, str]] = set()
        relations: list[Relation] = []

        for raw in raw_relations:
            if not isinstance(raw, dict):
                continue

            source_name = self._normalize_name(str(raw.get("source", "")))
            target_name = self._normalize_name(str(raw.get("target", "")))
            relation_name = self._normalize_relation(str(raw.get("relation", "")))
            context_value = raw.get("context")
            context = str(context_value).strip() if context_value else None

            if not source_name or not target_name or not relation_name:
                continue

            source_entity = entity_map.get(source_name.lower())
            target_entity = entity_map.get(target_name.lower())
            if source_entity is None or target_entity is None:
                continue

            dedup_key = (
                source_entity.name,
                relation_name,
                target_entity.name,
                chunk.doc_id,
                chunk.chunk_id,
            )
            if dedup_key in dedup:
                continue
            dedup.add(dedup_key)

            relations.append(
                Relation(
                    source=source_entity,
                    relation=relation_name,
                    target=target_entity,
                    context=context,
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    confidence=1.0,
                )
            )

        return relations

    async def extract_from_chunk(self, chunk: DocumentChunk) -> ExtractionResult:
        model = self.llm_client.model
        if len((chunk.text or "").strip()) < 100:
            return self._empty_result(chunk, model)

        started = time.perf_counter()
        messages = [
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": f"Extract entities and relations from this text:\n\n{chunk.text}"},
        ]

        try:
            llm_response = await self._call_llm(messages)
            content = llm_response.get("content", "")
            payload = json.loads(content) if isinstance(content, str) else {}
        except Exception as exc:  # noqa: BLE001
            extraction_ms = int((time.perf_counter() - started) * 1000)
            logger.warning(
                "Graph extraction parse failure",
                extra={"doc_id": chunk.doc_id, "chunk_id": chunk.chunk_id, "error": str(exc)},
            )
            return self._empty_result(chunk, model, extraction_ms)

        entities = self._parse_entities(payload)
        relations = self._parse_relations(payload, entities, chunk)
        extraction_ms = int((time.perf_counter() - started) * 1000)

        return ExtractionResult(
            doc_id=chunk.doc_id,
            chunk_id=chunk.chunk_id,
            entities=entities,
            relations=relations,
            extraction_ms=extraction_ms,
            llm_model=model,
        )

    async def extract_from_chunks(self, chunks: list[DocumentChunk]) -> list[ExtractionResult]:
        if not chunks:
            return []

        semaphore = asyncio.Semaphore(5)
        total = len(chunks)

        async def _run(index: int, chunk: DocumentChunk) -> ExtractionResult:
            logger.info(f"Extracting from chunk {index}/{total}")
            if len((chunk.text or "").strip()) < 100:
                return self._empty_result(chunk, self.llm_client.model)

            async with semaphore:
                return await self.extract_from_chunk(chunk)

        tasks = [_run(index + 1, chunk) for index, chunk in enumerate(chunks)]
        return await asyncio.gather(*tasks)


_graph_extractor: GraphExtractor | None = None


def get_graph_extractor() -> GraphExtractor:
    global _graph_extractor
    if _graph_extractor is None:
        _graph_extractor = GraphExtractor()
    return _graph_extractor
