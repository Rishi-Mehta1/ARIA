from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

import fitz
import pytest
from docx import Document

from ingestion.extractors import (
    DocxExtractor,
    ExtractionError,
    PyMuPDFExtractor,
    TxtExtractor,
    URLExtractor,
)


def _create_pdf(path: Path, text: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def _create_encrypted_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Encrypted content")
    doc.save(
        path,
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()


def _create_docx(path: Path) -> None:
    doc = Document()
    doc.add_paragraph("This is paragraph one.")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "A"
    table.rows[0].cells[1].text = "B"
    doc.save(path)


def test_pdf_extraction(tmp_path: Path) -> None:
    doc_dir = tmp_path / "doc_pdf"
    doc_dir.mkdir()
    pdf_path = doc_dir / "sample.pdf"
    _create_pdf(pdf_path, "Hello PDF world")

    extracted = PyMuPDFExtractor().extract(str(pdf_path))

    assert extracted.raw_text
    assert extracted.page_count is not None and extracted.page_count >= 1


def test_docx_extraction(tmp_path: Path) -> None:
    doc_dir = tmp_path / "doc_docx"
    doc_dir.mkdir()
    docx_path = doc_dir / "sample.docx"
    _create_docx(docx_path)

    extracted = DocxExtractor().extract(str(docx_path))

    assert extracted.raw_text
    assert "A | B" in extracted.raw_text


def test_txt_extraction(tmp_path: Path) -> None:
    doc_dir = tmp_path / "doc_txt"
    doc_dir.mkdir()
    txt_path = doc_dir / "sample.txt"
    txt_path.write_text("line1\nline2\nline3", encoding="utf-8")

    extracted = TxtExtractor().extract(str(txt_path))

    assert extracted.raw_text
    assert extracted.metadata["line_count"] == 3


def test_url_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResult:
        markdown = "# Title\n\nBody text"
        title = "Example"

    class FakeCrawler:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def arun(self, url, config):
            return FakeResult()

    class FakeConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    fake_module = types.SimpleNamespace(AsyncWebCrawler=FakeCrawler, CrawlerRunConfig=FakeConfig)
    monkeypatch.setitem(sys.modules, "crawl4ai", fake_module)

    extracted = asyncio.run(URLExtractor().extract_async("https://example.com"))
    assert extracted.raw_text == "# Title\n\nBody text"


def test_encrypted_pdf_raises(tmp_path: Path) -> None:
    doc_dir = tmp_path / "doc_pdf_encrypted"
    doc_dir.mkdir()
    pdf_path = doc_dir / "locked.pdf"
    _create_encrypted_pdf(pdf_path)

    with pytest.raises(ExtractionError):
        PyMuPDFExtractor().extract(str(pdf_path))
