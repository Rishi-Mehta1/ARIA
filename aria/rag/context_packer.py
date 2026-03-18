"""Context window packing utilities for grounded RAG prompts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

from core.config import get_settings

if TYPE_CHECKING:
    from rag.models import ChunkResult


class Citation(BaseModel):
    citation_index: int
    chunk_id: str
    doc_id: str
    filename: str | None
    source_url: str | None
    char_start: int
    char_end: int
    score: float

    @property
    def index(self) -> int:
        return self.citation_index


class PackedContext(BaseModel):
    context_string: str
    cited_chunks: list[Citation]
    citation_map: dict[int, Citation]
    total_chars: int
    chunks_included: int
    chunks_dropped: int

    @property
    def context_str(self) -> str:
        return self.context_string

    @property
    def citations(self) -> list[Citation]:
        return self.cited_chunks

    @property
    def chunks_used(self) -> int:
        return self.chunks_included


class PackerConfig(BaseModel):
    max_context_chars: int = 6000
    max_chunks: int = 5
    citation_style: str = "inline"
    include_metadata: bool = True


class ContextPacker:
    def get_default_config(
        self,
        *,
        max_context_chars: int | None = None,
        max_chunks: int | None = None,
    ) -> PackerConfig:
        settings = get_settings()
        return PackerConfig(
            max_context_chars=max_context_chars or settings.MAX_CONTEXT_CHARS,
            max_chunks=max_chunks or settings.RERANKER_TOP_N,
        )

    def pack(
        self,
        query: str,
        chunks: list["ChunkResult"],
        config: PackerConfig = PackerConfig(),
    ) -> PackedContext:
        sorted_chunks = sorted(chunks, key=lambda item: item.score, reverse=True)

        blocks: list[str] = []
        citations: list[Citation] = []
        total_chars = 0
        used = 0
        dropped = 0

        for chunk in sorted_chunks:
            if used >= config.max_chunks:
                dropped += 1
                continue

            if total_chars + len(chunk.text) > config.max_context_chars:
                dropped += 1
                continue

            idx = used + 1
            source = chunk.filename or chunk.source_url or "unknown"
            if config.citation_style == "footnote":
                block = f"{chunk.text} [{idx}]"
            else:
                if config.include_metadata:
                    block = (
                        f"[{idx}] Source: {source}\n"
                        f"    Relevance: {chunk.score:.3f}\n\n"
                        f"{chunk.text}"
                    )
                else:
                    block = f"[{idx}]\n{chunk.text}"

            blocks.append(block)
            citations.append(
                Citation(
                    citation_index=idx,
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    filename=chunk.filename,
                    source_url=chunk.source_url,
                    char_start=chunk.char_start,
                    char_end=chunk.char_end,
                    score=float(chunk.score),
                )
            )
            total_chars += len(chunk.text)
            used += 1

        context_str = "\n\n---\n\n".join(blocks)

        if config.citation_style == "footnote" and citations:
            footnotes = [
                f"[{c.citation_index}] {c.filename or c.source_url or 'unknown'} (doc_id={c.doc_id}, chunk_id={c.chunk_id})"
                for c in citations
            ]
            context_str = f"{context_str}\n\nReferences:\n" + "\n".join(footnotes)

        citation_map = {citation.citation_index: citation for citation in citations}

        return PackedContext(
            context_string=context_str,
            cited_chunks=citations,
            citation_map=citation_map,
            total_chars=total_chars,
            chunks_included=used,
            chunks_dropped=dropped,
        )

    def format_prompt(self, query: str, packed: PackedContext) -> str:
        return (
            "You are a helpful assistant. Answer the question using ONLY the provided context.\n"
            "For each claim, cite the source using [N] notation.\n"
            "If the context does not contain enough information, say so explicitly.\n\n"
            "--- CONTEXT ---\n"
            f"{packed.context_string}\n"
            "--- END CONTEXT ---\n\n"
            f"Question: {query}\n"
            "Answer:"
        )

    def format_citations_for_response(self, cited_chunks: list[Citation]) -> str:
        if not cited_chunks:
            return ""

        lines = ["Sources:"]
        for citation in cited_chunks:
            source = citation.filename or citation.source_url or "unknown"
            lines.append(
                (
                    f"[{citation.citation_index}] {source} "
                    f"(doc_id={citation.doc_id}, chunk_id={citation.chunk_id}, "
                    f"chars={citation.char_start}-{citation.char_end})"
                )
            )
        return "\n".join(lines)


_packer: ContextPacker | None = None


def get_context_packer() -> ContextPacker:
    global _packer
    if _packer is None:
        _packer = ContextPacker()
    return _packer


def get_default_packer_config() -> PackerConfig:
    settings = get_settings()
    return PackerConfig(max_context_chars=settings.MAX_CONTEXT_CHARS, max_chunks=settings.RERANKER_TOP_N)


def format_citations_for_response(cited_chunks: list[Citation]) -> str:
    return get_context_packer().format_citations_for_response(cited_chunks)
