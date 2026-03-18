"""Text extraction implementations for ingestion document sources."""

from __future__ import annotations

import asyncio
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import fitz
from docx import Document
from pydantic import BaseModel, Field

from ingestion.models import DocumentType


class ExtractionError(Exception):
    def __init__(self, doc_type: str, reason: str):
        super().__init__(f"{doc_type} extraction failed: {reason}")
        self.doc_type = doc_type
        self.reason = reason


class ExtractedDocument(BaseModel):
    doc_id: str
    raw_text: str
    page_count: int | None
    metadata: dict = Field(default_factory=dict)
    extraction_ms: int


class BaseExtractor:
    def extract(self, source: str) -> ExtractedDocument:
        raise NotImplementedError


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class PyMuPDFExtractor(BaseExtractor):
    def extract(self, source: str) -> ExtractedDocument:
        start = time.perf_counter()
        source_path = Path(source)
        doc_id = source_path.parent.name

        try:
            with fitz.open(source) as pdf:
                if pdf.is_encrypted or pdf.needs_pass:
                    raise ExtractionError("pdf", "Encrypted PDFs are not supported")

                pages = [page.get_text("text") for page in pdf]
                raw_text = _clean_text("\n\n".join(pages))
                metadata = {
                    "title": (pdf.metadata or {}).get("title"),
                    "author": (pdf.metadata or {}).get("author"),
                    "page_count": pdf.page_count,
                    "file_size_bytes": source_path.stat().st_size,
                    "source_path": str(source_path.resolve()),
                }
                extraction_ms = int((time.perf_counter() - start) * 1000)

                return ExtractedDocument(
                    doc_id=doc_id,
                    raw_text=raw_text,
                    page_count=pdf.page_count,
                    metadata=metadata,
                    extraction_ms=extraction_ms,
                )
        except ExtractionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("pdf", str(exc)) from exc


class DocxExtractor(BaseExtractor):
    def extract(self, source: str) -> ExtractedDocument:
        start = time.perf_counter()
        source_path = Path(source)
        doc_id = source_path.parent.name

        try:
            doc = Document(source)
            paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]

            table_rows: list[str] = []
            for table in doc.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    table_rows.append(" | ".join(cells))

            parts: list[str] = []
            if paragraphs:
                parts.append("\n\n".join(paragraphs))
            if table_rows:
                parts.append("\n".join(table_rows))

            raw_text = _clean_text("\n\n".join(parts))

            core = doc.core_properties
            metadata = {
                "title": core.title,
                "author": core.author,
                "paragraph_count": len(paragraphs),
                "source_path": str(source_path.resolve()),
            }
            extraction_ms = int((time.perf_counter() - start) * 1000)

            return ExtractedDocument(
                doc_id=doc_id,
                raw_text=raw_text,
                page_count=None,
                metadata=metadata,
                extraction_ms=extraction_ms,
            )
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("docx", str(exc)) from exc


class TxtExtractor(BaseExtractor):
    def extract(self, source: str) -> ExtractedDocument:
        start = time.perf_counter()
        source_path = Path(source)
        doc_id = source_path.parent.name

        encoding_used = "utf-8"
        try:
            try:
                raw = source_path.read_text(encoding="utf-8")
                encoding_used = "utf-8"
            except UnicodeDecodeError:
                raw = source_path.read_text(encoding="latin-1")
                encoding_used = "latin-1"

            raw_text = _clean_text(raw)
            metadata = {
                "file_size_bytes": source_path.stat().st_size,
                "line_count": len(raw.splitlines()),
                "encoding_used": encoding_used,
                "source_path": str(source_path.resolve()),
            }
            extraction_ms = int((time.perf_counter() - start) * 1000)

            return ExtractedDocument(
                doc_id=doc_id,
                raw_text=raw_text,
                page_count=None,
                metadata=metadata,
                extraction_ms=extraction_ms,
            )
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("txt", str(exc)) from exc


class URLExtractor(BaseExtractor):
    async def extract_async(self, source: str) -> ExtractedDocument:
        start = time.perf_counter()
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            from crawl4ai import AsyncWebCrawler, CrawlerRunConfig

            config = CrawlerRunConfig(
                word_count_threshold=10,
                remove_overlay_elements=True,
                process_iframes=False,
            )

            async def _run_crawl() -> ExtractedDocument:
                async with AsyncWebCrawler() as crawler:
                    result = await crawler.arun(url=source, config=config)

                markdown = getattr(result, "markdown", None)
                if markdown is None and hasattr(result, "content"):
                    markdown = result.content
                if markdown is None:
                    markdown = ""

                raw_text = _clean_text(str(markdown))
                metadata = {
                    "url": source,
                    "page_title": getattr(result, "title", None),
                    "crawled_at": now_iso,
                }
                extraction_ms = int((time.perf_counter() - start) * 1000)

                return ExtractedDocument(
                    doc_id="url_document",
                    raw_text=raw_text,
                    page_count=None,
                    metadata=metadata,
                    extraction_ms=extraction_ms,
                )

            return await asyncio.wait_for(_run_crawl(), timeout=30)
        except TimeoutError as exc:
            raise ExtractionError("url", "Extraction timed out after 30 seconds") from exc
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("url", str(exc)) from exc

    def extract(self, source: str) -> ExtractedDocument:
        raise ExtractionError("url", "Use extract_async for URL extraction")


def get_extractor(doc_type: DocumentType) -> BaseExtractor:
    if doc_type == DocumentType.PDF:
        return PyMuPDFExtractor()
    if doc_type == DocumentType.DOCX:
        return DocxExtractor()
    if doc_type == DocumentType.TXT:
        return TxtExtractor()
    if doc_type == DocumentType.URL:
        return URLExtractor()
    raise ExtractionError(str(doc_type), "Unsupported document type")
