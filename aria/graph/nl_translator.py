"""Natural-language to graph-query translation for ARIA."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from pydantic import BaseModel, Field

from core.llm import LLMClient
from core.logger import get_logger
from graph.cypher_builder import CypherBuilder
from graph.neo4j_store import Neo4jStore, get_neo4j_store
from graph.query_models import GraphSearchRequest, HopDepth

logger = get_logger(__name__)

NL_TO_GRAPH_SYSTEM_PROMPT = """
You are a knowledge graph query translator for ARIA.
Given a natural language question, extract the query intent and entities.

Return ONLY a JSON object - no markdown, no explanation:
{
  "intent": "entity_lookup | traversal | find_connection | entity_search | graph_stats",
  "entities": ["entity name 1", "entity name 2"],
  "hop_depth": 1 | 2 | 3,
  "relation_types": ["RELATION_TYPE"] | null,
  "entity_types": ["PERSON", "ORGANIZATION", ...] | null,
  "confidence": 0.0-1.0,
  "reasoning": "one line explaining your intent classification"
}

Intent rules:
- "entity_lookup"   -> question about a single entity ("Who is X?", "Tell me about X")
- "traversal"       -> explore connections from an entity ("What is X connected to?", "Show X's relationships")
- "find_connection" -> path between two entities ("How are X and Y connected?", "Link between X and Y")
- "entity_search"   -> find entities by partial name or type ("Find all organizations", "Search for companies named X")
- "graph_stats"     -> counts and overview ("How many entities?", "What's in the graph?")

Hop depth rules:
- Default to 1. Use 2 if question implies indirect connections ("friends of friends", "related to").
- Use 3 only if explicitly asked for deep traversal.
""".strip()


class NLQueryIntent(BaseModel):
    intent: str
    entities: list[str] = Field(default_factory=list)
    hop_depth: int = 1
    relation_types: list[str] | None = None
    entity_types: list[str] | None = None
    confidence: float = 1.0
    reasoning: str | None = None


class NLTranslationResult(BaseModel):
    original_query: str
    intent: NLQueryIntent
    resolved_entities: list[str]
    unresolved: list[str]
    cypher_used: str | None
    result: Any
    translation_ms: int
    execution_ms: int


class NLGraphTranslator:
    def __init__(self, llm_client: LLMClient | None = None, neo4j_store: Neo4jStore | None = None) -> None:
        self.llm_client = llm_client or LLMClient()
        self.neo4j_store = neo4j_store or get_neo4j_store()

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        content = text.strip()
        if not content:
            raise ValueError("empty LLM content")

        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?", "", content).strip()
            content = re.sub(r"```$", "", content).strip()

        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "Direct JSON parse failed; falling back to regex extraction",
                extra={"error": str(exc)},
            )

        match = re.search(r"\{.*\}", content, flags=re.DOTALL)
        if not match:
            raise ValueError("no JSON object found")
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            raise ValueError("parsed JSON is not an object")
        return parsed

    def translate(self, query: str) -> NLQueryIntent:
        start = time.perf_counter()
        messages = [
            {"role": "system", "content": NL_TO_GRAPH_SYSTEM_PROMPT},
            {"role": "user", "content": query},
        ]

        try:
            response = self.llm_client.chat(messages=messages, reasoning_enabled=False)
            parsed = self._extract_json_object(str(response.get("content") or ""))
            intent = NLQueryIntent.model_validate(parsed)
            intent.hop_depth = min(max(int(intent.hop_depth or 1), 1), 3)
            intent.confidence = min(max(float(intent.confidence), 0.0), 1.0)
        except Exception as exc:  # noqa: BLE001
            intent = NLQueryIntent(
                intent="entity_search",
                entities=[query],
                confidence=0.3,
                reasoning="fallback: parse failed",
            )
            logger.warning("NL translate parse fallback", extra={"error": str(exc), "query_preview": query[:80]})

        translation_ms = int((time.perf_counter() - start) * 1000)
        logger.info(
            "NL translate complete",
            extra={
                "intent": intent.intent,
                "entities_count": len(intent.entities),
                "confidence": intent.confidence,
                "translation_ms": translation_ms,
            },
        )
        return intent

    def disambiguate(self, entity_names: list[str]) -> tuple[list[str], list[str]]:
        resolved: list[str] = []
        unresolved: list[str] = []

        for original in entity_names:
            candidate = original.strip()
            if not candidate:
                continue

            matched_name: str | None = None

            exact = self.neo4j_store.lookup_entity(candidate)
            if exact is not None:
                matched_name = exact.entity.name

            if matched_name is None:
                title_case = self.neo4j_store.lookup_entity(candidate.title())
                if title_case is not None:
                    matched_name = title_case.entity.name

            if matched_name is None:
                partial = self.neo4j_store.search_entities(candidate, limit=5)
                if len(partial) == 1:
                    matched_name = partial[0].name
                elif 2 <= len(partial) <= 5:
                    matched_name = sorted(partial, key=lambda item: item.doc_count, reverse=True)[0].name

            if matched_name is None:
                unresolved.append(candidate)
                logger.info("NL disambiguation unresolved", extra={"entity_candidate": candidate})
            else:
                if matched_name not in resolved:
                    resolved.append(matched_name)
                logger.info(
                    "NL disambiguation resolved",
                    extra={"entity_candidate": candidate, "resolved_entity": matched_name},
                )

        return resolved, unresolved

    def execute(self, query: str, *, max_hops: int = 2, limit: int = 50) -> NLTranslationResult:
        intent_start = time.perf_counter()
        intent = self.translate(query)
        resolved, unresolved = self.disambiguate(intent.entities)
        translation_ms = int((time.perf_counter() - intent_start) * 1000)

        execution_start = time.perf_counter()
        result: Any = None
        cypher_used: str | None = None

        if intent.intent == "entity_lookup":
            if resolved:
                cypher_used, _ = CypherBuilder.entity_lookup(resolved[0])
                result = self.neo4j_store.lookup_entity(resolved[0])
            elif intent.entities:
                cypher_used, _ = CypherBuilder.entity_search(intent.entities[0], limit=limit)
                result = self.neo4j_store.search_entities(intent.entities[0], limit=limit)
            else:
                result = None

        elif intent.intent == "traversal":
            if resolved:
                hops = min(max(int(intent.hop_depth), 1), max_hops)
                req = GraphSearchRequest(
                    entity_name=resolved[0],
                    hop_depth=HopDepth(hops),
                    relation_types=intent.relation_types,
                    entity_types=intent.entity_types,
                    limit=limit,
                )
                cypher_used, _ = CypherBuilder.traversal(
                    name=req.entity_name,
                    hop_depth=int(req.hop_depth),
                    relation_types=req.relation_types,
                    entity_types=req.entity_types,
                    limit=req.limit,
                )
                result = self.neo4j_store.traverse(req)
            else:
                result = None

        elif intent.intent == "find_connection":
            if len(resolved) >= 2:
                hops = min(max(int(intent.hop_depth), 1), max_hops)
                cypher_used, _ = CypherBuilder.find_connection(resolved[0], resolved[1], max_hops=hops)
                result = self.neo4j_store.find_connection(resolved[0], resolved[1], max_hops=hops)
            else:
                result = {
                    "message": "Insufficient resolved entities for connection query",
                    "resolved_entities": resolved,
                    "unresolved": unresolved,
                }

        elif intent.intent == "entity_search":
            term = intent.entities[0] if intent.entities else query
            cypher_used, _ = CypherBuilder.entity_search(term, limit=limit)
            result = self.neo4j_store.search_entities(term, limit=limit)

        elif intent.intent == "graph_stats":
            cypher_used, _ = CypherBuilder.graph_stats()
            result = self.neo4j_store.get_graph_stats()

        else:
            term = query
            cypher_used, _ = CypherBuilder.entity_search(term, limit=limit)
            result = self.neo4j_store.search_entities(term, limit=limit)
            intent = intent.model_copy(update={"intent": "entity_search", "confidence": min(intent.confidence, 0.5)})

        execution_ms = int((time.perf_counter() - execution_start) * 1000)
        return NLTranslationResult(
            original_query=query,
            intent=intent,
            resolved_entities=resolved,
            unresolved=unresolved,
            cypher_used=cypher_used,
            result=result,
            translation_ms=translation_ms,
            execution_ms=execution_ms,
        )


_nl_translator: NLGraphTranslator | None = None


def get_nl_translator() -> NLGraphTranslator:
    global _nl_translator
    if _nl_translator is None:
        _nl_translator = NLGraphTranslator()
    return _nl_translator
