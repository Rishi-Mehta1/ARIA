from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from threading import Lock
import time

import pytest

from graph.extractor import GraphExtractor
from ingestion.chunker import DocumentChunk


class FakeLLMClient:
    def __init__(self, content: str = "") -> None:
        self.content = content
        self.model = "openai/gpt-oss-120b:free"

    def chat(self, messages, reasoning_enabled: bool = False, **kwargs):
        return {"role": "assistant", "content": self.content}


def _make_chunk(index: int, text: str) -> DocumentChunk:
    now = datetime.now(timezone.utc).isoformat()
    return DocumentChunk(
        chunk_id=f"doc1_chunk_{index}",
        doc_id="doc1",
        text=text,
        chunk_index=index,
        total_chunks=1,
        char_start=0,
        char_end=len(text),
        metadata={
            "doc_id": "doc1",
            "filename": "sample.txt",
            "doc_type": "txt",
            "chunk_index": index,
            "total_chunks": 1,
            "char_start": 0,
            "char_end": len(text),
            "source_url": None,
            "page_count": None,
            "created_at": now,
        },
    )


@pytest.mark.asyncio
async def test_extraction_returns_entities(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "entities": [
            {"name": "openai", "entity_type": "ORGANIZATION", "description": "AI research company"},
            {"name": "sam altman", "entity_type": "PERSON", "description": None},
            {"name": "san francisco", "entity_type": "LOCATION", "description": None},
        ],
        "relations": [],
    }
    extractor = GraphExtractor()
    extractor.llm_client = FakeLLMClient(json.dumps(payload))

    result = await extractor.extract_from_chunk(_make_chunk(0, "OpenAI was founded and based in San Francisco." * 5))

    assert len(result.entities) == 3


@pytest.mark.asyncio
async def test_extraction_returns_relations() -> None:
    payload = {
        "entities": [
            {"name": "openai", "entity_type": "ORGANIZATION", "description": None},
            {"name": "sam altman", "entity_type": "PERSON", "description": None},
        ],
        "relations": [
            {
                "source": "openai",
                "relation": "founded by",
                "target": "sam altman",
                "context": "OpenAI was founded by Sam Altman.",
            }
        ],
    }
    extractor = GraphExtractor()
    extractor.llm_client = FakeLLMClient(json.dumps(payload))

    result = await extractor.extract_from_chunk(_make_chunk(1, "OpenAI was founded by Sam Altman." * 5))

    assert len(result.relations) == 1
    assert result.relations[0].source.name == "Openai"
    assert result.relations[0].target.name == "Sam Altman"


@pytest.mark.asyncio
async def test_entity_name_normalized() -> None:
    payload = {
        "entities": [
            {"name": "the openai company", "entity_type": "ORGANIZATION", "description": None}
        ],
        "relations": [],
    }
    extractor = GraphExtractor()
    extractor.llm_client = FakeLLMClient(json.dumps(payload))

    result = await extractor.extract_from_chunk(_make_chunk(2, "the openai company builds models" * 6))

    assert result.entities[0].name == "The Openai Company"


@pytest.mark.asyncio
async def test_relation_normalized() -> None:
    payload = {
        "entities": [
            {"name": "openai", "entity_type": "ORGANIZATION", "description": None},
            {"name": "sam altman", "entity_type": "PERSON", "description": None},
        ],
        "relations": [
            {
                "source": "openai",
                "relation": "founded by",
                "target": "sam altman",
                "context": "OpenAI was founded by Sam Altman.",
            }
        ],
    }
    extractor = GraphExtractor()
    extractor.llm_client = FakeLLMClient(json.dumps(payload))

    result = await extractor.extract_from_chunk(_make_chunk(3, "OpenAI was founded by Sam Altman." * 5))

    assert result.relations[0].relation == "FOUNDED_BY"


@pytest.mark.asyncio
async def test_malformed_json_returns_empty() -> None:
    extractor = GraphExtractor()
    extractor.llm_client = FakeLLMClient("not json at all")

    result = await extractor.extract_from_chunk(_make_chunk(4, "This is long enough text for extraction." * 6))

    assert result.entities == []
    assert result.relations == []


@pytest.mark.asyncio
async def test_short_chunk_skipped() -> None:
    called = 0

    class TrackingLLM(FakeLLMClient):
        def chat(self, messages, reasoning_enabled: bool = False, **kwargs):
            nonlocal called
            called += 1
            return super().chat(messages, reasoning_enabled=reasoning_enabled, **kwargs)

    extractor = GraphExtractor()
    extractor.llm_client = TrackingLLM(json.dumps({"entities": [], "relations": []}))

    result = await extractor.extract_from_chunk(_make_chunk(5, "x" * 50))

    assert called == 0
    assert result.entities == []


@pytest.mark.asyncio
async def test_semaphore_limits_concurrency() -> None:
    active = 0
    max_active = 0
    lock = Lock()

    class TrackingLLM(FakeLLMClient):
        def chat(self, messages, reasoning_enabled: bool = False, **kwargs):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return {"role": "assistant", "content": json.dumps({"entities": [], "relations": []})}

    extractor = GraphExtractor()
    extractor.llm_client = TrackingLLM()

    chunks = [_make_chunk(i, "Long enough content for extraction. " * 10) for i in range(20)]
    await extractor.extract_from_chunks(chunks)

    assert max_active <= 5
