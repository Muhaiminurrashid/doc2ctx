"""Extractor tests for DOCX, PPTX, PDF and dispatch."""

from __future__ import annotations

from pathlib import Path

import pytest

from doc2ctx.extractors import extract
from doc2ctx.extractors.docx import extract_docx
from doc2ctx.extractors.pdf import extract_pdf
from doc2ctx.extractors.pptx import extract_pptx
from doc2ctx.model import ConversionError, Page


def test_docx_extracts_headings_lists_and_tables(tmp_path, docx_factory) -> None:
    path = docx_factory(tmp_path / "sample.docx", table=True)

    extraction = extract_docx(path)
    markdown = extraction.pages[0].markdown

    assert extraction.label == "page"
    assert len(extraction.pages) == 1
    assert "# Sample Document" in markdown
    assert "# Alpha" in markdown
    assert "# Beta" in markdown
    assert "- First bullet" in markdown
    assert "  - Nested bullet" in markdown
    assert "| Name | Value |" in markdown
    assert "| Alpha | One |" in markdown
    assert "Alpha body text" in extraction.raw_text


def test_docx_empty_document(tmp_path, docx_factory) -> None:
    path = docx_factory(tmp_path / "empty.docx", empty=True)

    extraction = extract_docx(path)

    assert extraction.raw_text == ""
    assert extraction.pages[0].markdown == ""


def test_pptx_extracts_titles_bullets_notes_and_tables(tmp_path, pptx_factory) -> None:
    path = pptx_factory(tmp_path / "deck.pptx", notes="Remember this", table=True)

    extraction = extract_pptx(path)

    assert extraction.label == "slide"
    assert len(extraction.pages) == 2
    first = extraction.pages[0].markdown
    second = extraction.pages[1].markdown
    assert first.startswith("## First Slide")
    assert second.startswith("## Second Slide")
    assert "- First Slide bullet" in first
    assert "  - Nested bullet" in first
    assert "| Name | Value |" in first
    assert "> **Speaker notes:** Remember this" in first
    assert "Remember this" in extraction.raw_text


def test_pptx_empty_slide(tmp_path, pptx_factory) -> None:
    path = pptx_factory(tmp_path / "empty.pptx", empty=True)

    extraction = extract_pptx(path)

    assert len(extraction.pages) == 1
    assert extraction.pages[0].markdown == ""


def test_pdf_extracts_pages_and_text(tmp_path, pdf_factory) -> None:
    path = pdf_factory(tmp_path / "sample.pdf")

    extraction = extract_pdf(path)

    assert extraction.label == "page"
    assert len(extraction.pages) == 2
    assert "Artificial intelligence" in extraction.raw_text
    assert "Artificial intelligence" in extraction.pages[0].markdown
    assert extraction.warnings == []


def test_pdf_unknown_engine_raises(tmp_path, pdf_factory) -> None:
    path = pdf_factory(tmp_path / "sample.pdf")

    with pytest.raises(ConversionError, match="unknown PDF engine"):
        extract_pdf(path, engine="nope")


def test_pdf_markitdown_merges_pages_warning(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "sample.pdf")
    monkeypatch.setattr(
        "doc2ctx.extractors.pdf._extract_markitdown",
        lambda _path: [Page(1, "merged text")],
    )

    extraction = extract_pdf(path, engine="markitdown")

    assert extraction.pages[0].markdown == "merged text"
    assert any(
        "does not preserve page boundaries" in item for item in extraction.warnings
    )


def test_pdf_scanned_warning(tmp_path, pdf_factory) -> None:
    path = pdf_factory(tmp_path / "blank.pdf", pages=("",))

    extraction = extract_pdf(path)

    assert any("looks scanned" in item for item in extraction.warnings)


def test_extract_dispatches_supported_suffix_case_insensitively(
    tmp_path, docx_factory
) -> None:
    path = docx_factory(tmp_path / "sample.DOCX")

    extraction = extract(path)

    assert extraction.pages


def test_extract_rejects_unsupported_suffix(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")

    with pytest.raises(ConversionError, match="unsupported file type"):
        extract(path)


def test_legacy_document_without_libreoffice_fails(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "old.doc"
    path.write_bytes(b"not really a doc")
    monkeypatch.setattr("doc2ctx.extractors.legacy._soffice", lambda: None)

    with pytest.raises(ConversionError, match="needs LibreOffice"):
        extract(path)
