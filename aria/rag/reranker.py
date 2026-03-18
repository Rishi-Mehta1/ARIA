"""Reranking service for retrieval candidates."""

from __future__ import annotations

import time
from enum import Enum

from pydantic import BaseModel

from core.config import get_settings
from core.logger import get_logger
from rag.models import ChunkResult

logger = get_logger(__name__)


class RerankerBackend(str, Enum):
    COHERE = "cohere"
    LOCAL = "local"
    NONE = "none"


class RerankerConfig(BaseModel):
    backend: RerankerBackend = RerankerBackend.LOCAL
    top_n: int = 5
    batch_size: int = 16
    cohere_model: str = "rerank-english-v3.0"


class Reranker:
    def __init__(
        self,
        config: RerankerConfig = RerankerConfig(),
        local_model=None,
        cohere_client=None,
    ) -> None:
        self.config = config
        self._local_model = local_model
        self._cohere_client = cohere_client

    def _get_local_model(self):
        if self._local_model is not None:
            return self._local_model

        from sentence_transformers import CrossEncoder

        self._local_model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        return self._local_model

    def _get_cohere_client(self):
        if self._cohere_client is not None:
            return self._cohere_client

        settings = get_settings()
        if not settings.COHERE_API_KEY:
            raise RuntimeError("COHERE_API_KEY is required when RERANKER_BACKEND=cohere")

        import cohere

        self._cohere_client = cohere.Client(api_key=settings.COHERE_API_KEY)
        return self._cohere_client

    def rerank(self, query: str, chunks: list[ChunkResult], top_n: int | None = None) -> list[ChunkResult]:
        start = time.perf_counter()
        effective_top_n = top_n or self.config.top_n

        if not chunks:
            return []

        backend = self.config.backend
        try:
            if backend == RerankerBackend.NONE:
                output = chunks[:effective_top_n]
                logger.info(
                    "Rerank completed",
                    extra={
                        "backend": backend.value,
                        "input_count": len(chunks),
                        "output_count": len(output),
                        "rerank_ms": int((time.perf_counter() - start) * 1000),
                    },
                )
                return output

            if backend == RerankerBackend.LOCAL:
                model = self._get_local_model()
                valid_chunks: list[ChunkResult] = []
                pairs: list[tuple[str, str]] = []
                for chunk in chunks:
                    try:
                        if not chunk.text:
                            continue
                        pairs.append((query, chunk.text))
                        valid_chunks.append(chunk)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Skipping chunk during local rerank pair build", extra={"error": str(exc)})

                if not pairs:
                    return []

                scores = model.predict(pairs, batch_size=self.config.batch_size)
                reranked = []
                for chunk, score in zip(valid_chunks, scores):
                    reranked.append(
                        chunk.model_copy(update={"score": float(score)})
                    )

                reranked.sort(key=lambda item: item.score, reverse=True)
                output = reranked[:effective_top_n]
                logger.info(
                    "Rerank completed",
                    extra={
                        "backend": backend.value,
                        "input_count": len(chunks),
                        "output_count": len(output),
                        "rerank_ms": int((time.perf_counter() - start) * 1000),
                    },
                )
                return output

            if backend == RerankerBackend.COHERE:
                client = self._get_cohere_client()
                documents = []
                valid_chunks = []
                for chunk in chunks:
                    try:
                        if not chunk.text:
                            continue
                        documents.append(chunk.text)
                        valid_chunks.append(chunk)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Skipping chunk during cohere rerank preparation", extra={"error": str(exc)})

                if not documents:
                    return []

                response = client.rerank(
                    query=query,
                    documents=documents,
                    model=self.config.cohere_model,
                    top_n=min(effective_top_n, len(documents)),
                )

                reranked: list[ChunkResult] = []
                for result in getattr(response, "results", []):
                    try:
                        idx = int(result.index)
                        if idx < 0 or idx >= len(valid_chunks):
                            continue
                        reranked.append(
                            valid_chunks[idx].model_copy(
                                update={"score": float(result.relevance_score)}
                            )
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Skipping malformed cohere rerank result", extra={"error": str(exc)})

                logger.info(
                    "Rerank completed",
                    extra={
                        "backend": backend.value,
                        "input_count": len(chunks),
                        "output_count": len(reranked),
                        "rerank_ms": int((time.perf_counter() - start) * 1000),
                    },
                )
                return reranked[:effective_top_n]

            raise RuntimeError(f"Unsupported reranker backend: {backend}")
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("Rerank failed, returning passthrough top_n", extra={"error": str(exc)})
            return chunks[:effective_top_n]


_reranker: Reranker | None = None


def get_reranker() -> Reranker:
    global _reranker
    if _reranker is None:
        settings = get_settings()
        backend = RerankerBackend(settings.RERANKER_BACKEND.lower())
        _reranker = Reranker(
            config=RerankerConfig(
                backend=backend,
                top_n=settings.RERANKER_TOP_N,
            )
        )
    return _reranker
