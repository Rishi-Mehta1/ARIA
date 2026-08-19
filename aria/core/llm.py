"""LLM and embedding clients for ARIA."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from langchain_huggingface import HuggingFaceEmbeddings
from openai import OpenAI

from core.config import get_settings
from core.logger import get_logger

logger = get_logger(__name__)

_embeddings: HuggingFaceEmbeddings | None = None


class LLMClient:
    """Reusable OpenRouter client based on the OpenAI-compatible SDK."""

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings.OPENROUTER_BASE_URL
        self.api_key = settings.OPENROUTER_API_KEY
        self.model = settings.OPENROUTER_MODEL
        self.reasoning_enabled = settings.OPENROUTER_REASONING_ENABLED
        self.client = OpenAI(base_url=self.base_url, api_key=self.api_key)

    def chat(
        self,
        messages: list[dict[str, Any]],
        reasoning_enabled: bool | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Call OpenRouter and return an assistant message dict ready for conversation history."""
        effective_reasoning = self.reasoning_enabled if reasoning_enabled is None else reasoning_enabled

        request_payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            **kwargs,
        }
        if effective_reasoning:
            request_payload["extra_body"] = {"reasoning": {"enabled": True}}

        response = self.client.chat.completions.create(**request_payload)
        assistant_msg = response.choices[0].message

        assistant_dict: dict[str, Any] = {
            "role": assistant_msg.role,
            "content": assistant_msg.content,
            "reasoning_details": getattr(assistant_msg, "reasoning_details", None),
        }

        if getattr(assistant_msg, "tool_calls", None):
            assistant_dict["tool_calls"] = [
                tool_call.model_dump(exclude_none=True) for tool_call in assistant_msg.tool_calls
            ]

        return assistant_dict

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        reasoning_enabled: bool | None = None,
        **kwargs: Any,
    ) -> Iterator[dict[str, Any]]:
        """Stream OpenRouter deltas as normalized chunks for token-level SSE output."""
        effective_reasoning = self.reasoning_enabled if reasoning_enabled is None else reasoning_enabled

        request_payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            **kwargs,
        }
        if effective_reasoning:
            request_payload["extra_body"] = {"reasoning": {"enabled": True}}

        stream = self.client.chat.completions.create(**request_payload)

        for chunk in stream:
            if not chunk.choices:
                continue

            choice = chunk.choices[0]
            delta = choice.delta

            parsed_calls: list[dict[str, Any]] = []
            if getattr(delta, "tool_calls", None):
                for tool_call in delta.tool_calls:
                    fn = getattr(tool_call, "function", None)
                    parsed_calls.append({
                        "index": getattr(tool_call, "index", 0),
                        "id": getattr(tool_call, "id", None),
                        "type": getattr(tool_call, "type", "function"),
                        "function": {
                            "name": getattr(fn, "name", None) if fn else None,
                            "arguments": getattr(fn, "arguments", None) if fn else None,
                        },
                    })

            content = getattr(delta, "content", None)
            if isinstance(content, list):
                content = "".join(
                    item.get("text", "") if isinstance(item, dict) else str(item)
                    for item in content
                )

            yield {
                "content": content or "",
                "tool_calls": parsed_calls,
                "finish_reason": getattr(choice, "finish_reason", None),
            }


def get_embeddings() -> HuggingFaceEmbeddings:
    """Return a singleton embedding model, initialized lazily on first use."""
    global _embeddings
    settings = get_settings()

    if _embeddings is None:
        logger.info("Initializing embedding model", extra={"model_name": settings.EMBEDDING_MODEL_NAME})
        _embeddings = HuggingFaceEmbeddings(model_name=settings.EMBEDDING_MODEL_NAME)

    return _embeddings
