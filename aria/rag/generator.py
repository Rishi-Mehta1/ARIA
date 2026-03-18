"""Grounded answer generation for RAG responses."""

from __future__ import annotations

import json
import time

from pydantic import BaseModel

from core.llm import LLMClient
from core.logger import get_logger
from rag.context_packer import PackedContext, format_citations_for_response

logger = get_logger(__name__)

RAG_SYSTEM_PROMPT = """You are ARIA, a precise and helpful research assistant.
Answer the user's question using ONLY the provided context.
Rules:
- Cite sources inline using [N] notation matching the context markers
- If the context does not contain enough information, say so explicitly
- Never fabricate facts not present in the context
- Be concise — answer directly, then support with evidence
- If multiple chunks support the same point, cite all relevant markers"""


class GeneratorConfig(BaseModel):
    system_prompt: str = RAG_SYSTEM_PROMPT
    max_tokens: int = 1024
    reasoning_enabled: bool = False
    include_sources: bool = True
    temperature: float | None = None


class GeneratorResult(BaseModel):
    answer: str
    reasoning: str | None
    model_used: str
    generate_ms: int
    prompt_chars: int
    answer_chars: int
    chunks_used: int


class RAGGenerator:
    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm_client = llm_client or LLMClient()

    def generate(
        self,
        query: str,
        packed: PackedContext,
        config: GeneratorConfig = GeneratorConfig(),
    ) -> GeneratorResult:
        start = time.perf_counter()
        user_prompt = f"Context:\n{packed.context_string}\n\nQuestion: {query}"
        messages = [
            {"role": "system", "content": config.system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        call_kwargs: dict = {"max_tokens": config.max_tokens}
        if config.temperature is not None:
            call_kwargs["temperature"] = config.temperature

        response = self.llm_client.chat(
            messages,
            reasoning_enabled=config.reasoning_enabled,
            **call_kwargs,
        )

        answer = str(response.get("content") or "")
        if config.include_sources:
            formatted = format_citations_for_response(packed.cited_chunks)
            if formatted:
                answer = f"{answer}\n\n{formatted}" if answer else formatted

        reasoning_raw = response.get("reasoning_details")
        reasoning: str | None
        if reasoning_raw is None:
            reasoning = None
        elif isinstance(reasoning_raw, str):
            reasoning = reasoning_raw
        else:
            reasoning = json.dumps(reasoning_raw, ensure_ascii=True)

        generate_ms = int((time.perf_counter() - start) * 1000)
        answer_chars = len(answer)

        logger.info(
            "RAG generation complete",
            extra={
                "query_preview": query[:50],
                "chunks_used": packed.chunks_included,
                "answer_chars": answer_chars,
                "generate_ms": generate_ms,
            },
        )

        return GeneratorResult(
            answer=answer,
            reasoning=reasoning,
            model_used=self.llm_client.model,
            generate_ms=generate_ms,
            prompt_chars=len(config.system_prompt) + len(user_prompt),
            answer_chars=answer_chars,
            chunks_used=packed.chunks_included,
        )


_generator: RAGGenerator | None = None


def get_generator() -> RAGGenerator:
    global _generator
    if _generator is None:
        _generator = RAGGenerator()
    return _generator
