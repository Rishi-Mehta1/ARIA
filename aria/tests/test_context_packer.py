from __future__ import annotations

from rag.context_packer import ContextPacker, PackerConfig
from rag.models import ChunkResult


def make_chunks(count: int, text_size: int = 200) -> list[ChunkResult]:
    chunks: list[ChunkResult] = []
    text = "x" * text_size
    for i in range(count):
        chunks.append(
            ChunkResult(
                chunk_id=f"chunk-{i}",
                doc_id="doc-1",
                text=f"{text}{i}",
                score=1.0 - (i * 0.05),
                chunk_index=i,
                char_start=i * text_size,
                char_end=(i + 1) * text_size,
                filename="doc.txt",
                doc_type="txt",
                source_url=None,
                page_count=None,
                metadata={},
            )
        )
    return chunks


def test_pack_respects_char_budget() -> None:
    packer = ContextPacker()
    packed = packer.pack(
        query="q",
        chunks=make_chunks(5, text_size=300),
        config=PackerConfig(max_context_chars=500, max_chunks=5),
    )
    assert packed.total_chars <= 500


def test_pack_respects_max_chunks() -> None:
    packer = ContextPacker()
    packed = packer.pack(
        query="q",
        chunks=make_chunks(10, text_size=100),
        config=PackerConfig(max_context_chars=5000, max_chunks=3),
    )
    assert packed.chunks_used == 3


def test_citations_are_sequential() -> None:
    packer = ContextPacker()
    packed = packer.pack(query="q", chunks=make_chunks(4, text_size=120))
    assert [c.index for c in packed.citations] == list(range(1, len(packed.citations) + 1))


def test_chunks_dropped_counted() -> None:
    packer = ContextPacker()
    packed = packer.pack(
        query="q",
        chunks=make_chunks(5, text_size=500),
        config=PackerConfig(max_context_chars=600, max_chunks=5),
    )
    assert packed.chunks_dropped > 0


def test_inline_citation_format() -> None:
    packer = ContextPacker()
    packed = packer.pack(
        query="q",
        chunks=make_chunks(2, text_size=120),
        config=PackerConfig(citation_style="inline"),
    )
    assert "[1]" in packed.context_str
    assert "Source:" in packed.context_str


def test_footnote_citation_format() -> None:
    packer = ContextPacker()
    packed = packer.pack(
        query="q",
        chunks=make_chunks(2, text_size=120),
        config=PackerConfig(citation_style="footnote"),
    )
    assert "References:" in packed.context_str
    assert "[1]" in packed.context_str


def test_format_prompt_contains_context() -> None:
    packer = ContextPacker()
    packed = packer.pack(query="q", chunks=make_chunks(2, text_size=100))
    prompt = packer.format_prompt("q", packed)
    assert packed.context_str in prompt


def test_format_prompt_contains_query() -> None:
    packer = ContextPacker()
    packed = packer.pack(query="my query", chunks=make_chunks(2, text_size=100))
    prompt = packer.format_prompt("my query", packed)
    assert "Question: my query" in prompt
