"""Extractor tests for DOCX, PPTX, PDF and dispatch."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from doc2ctx.extractors import extract
from doc2ctx.extractors.docx import extract_docx
from doc2ctx.extractors.pdf import extract_pdf
from doc2ctx.extractors.pptx import extract_pptx
from doc2ctx.markdown import escape_table_cell
from doc2ctx.model import ConversionError, Page


def test_escape_table_cell() -> None:
    assert escape_table_cell("a|b") == r"a\|b"
    assert escape_table_cell("a\\b") == r"a\\b"
    assert escape_table_cell("line one\r\nline two") == "line one line two"


def test_docx_table_escapes_pipes_and_newlines(tmp_path) -> None:
    from docx import Document

    path = tmp_path / "table.docx"
    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "a|b"
    table.cell(1, 1).text = "line one\nline two"
    document.save(str(path))

    markdown = extract_docx(path).pages[0].markdown

    assert r"a\|b" in markdown
    assert "line one line two" in markdown


def test_pptx_table_escapes_pipes_and_newlines(tmp_path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    path = tmp_path / "table.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    table = slide.shapes.add_table(
        2, 2, Inches(1), Inches(1), Inches(4), Inches(1)
    ).table
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "a|b"
    table.cell(1, 1).text = "line one\nline two"
    presentation.save(str(path))

    markdown = extract_pptx(path).pages[0].markdown

    assert r"a\|b" in markdown
    assert "line one line two" in markdown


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


def _install_fake_tesseract(
    monkeypatch,
    *,
    stdout: bytes = b"OCR extracted text\f",
    stderr: bytes = b"",
    returncode: int = 0,
) -> list[tuple[list[str], dict]]:
    calls: list[tuple[list[str], dict]] = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(
            command, returncode, stdout=stdout, stderr=stderr
        )

    monkeypatch.setattr(
        "doc2ctx.extractors.pdf.shutil.which", lambda name: "/usr/bin/tesseract"
    )
    monkeypatch.setattr("doc2ctx.extractors.pdf.subprocess.run", fake_run)
    return calls


def _install_fake_rapidocr(
    monkeypatch, *, txts: tuple[str, ...] = ("Rapid OCR text",)
) -> list[tuple[str, object]]:
    calls: list[tuple[str, object]] = []

    class FakeRapidOCR:
        def __init__(self, params=None):
            calls.append(("init", params))

        def __call__(self, png):
            calls.append(("ocr", png))
            return SimpleNamespace(txts=txts)

    monkeypatch.setattr("rapidocr.RapidOCR", FakeRapidOCR)
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)
    return calls


def test_pdf_ocr_is_opt_in(tmp_path, scanned_pdf_factory, monkeypatch) -> None:
    path = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("",))
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=False)

    assert calls == []
    assert any("looks scanned" in item for item in extraction.warnings)


def test_pdf_ocr_does_not_rerun_short_digital_page(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(
        tmp_path / "short.pdf", pages=("This short digital page has no images.",)
    )
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=True)

    assert calls == []
    assert "This short digital page has no images." in extraction.pages[0].markdown


def test_pdf_ocr_runs_on_scanned_page_with_sparse_text(
    tmp_path, scanned_pdf_factory, monkeypatch
) -> None:
    import pymupdf

    source = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("",))
    path = tmp_path / "scan-header.pdf"
    document = pymupdf.open(str(source))
    document[0].insert_text(
        (72, 72), "Journal of Example Studies Volume 12 Number 3", fontsize=10
    )
    document.save(str(path))
    document.close()
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=True)

    assert len(calls) == 1
    assert extraction.pages[0].markdown == "OCR extracted text"


def test_pdf_ocr_preserves_short_native_text_when_ocr_empty(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "short.pdf", pages=("Title",))
    _install_fake_tesseract(monkeypatch, stdout=b"")

    extraction = extract_pdf(path, ocr=True)

    assert "Title" in extraction.pages[0].markdown
    assert "Title" in extraction.raw_text
    assert any("OCR found no text on page(s) 1" in item for item in extraction.warnings)


def test_pdf_ocr_replaces_scanned_page(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=True, ocr_lang="eng+ben")

    assert extraction.pages[0].markdown == "OCR extracted text"
    assert "OCR extracted text" in extraction.raw_text
    assert not any("looks scanned" in item for item in extraction.warnings)
    command, kwargs = calls[0]
    assert command[0] == "/usr/bin/tesseract"
    assert "stdin" in command
    assert "stdout" in command
    assert command[command.index("-l") + 1] == "eng+ben"
    assert kwargs["input"].startswith(b"\x89PNG")


def test_pdf_ocr_skips_text_pages(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "digital.pdf")
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=True)

    assert calls == []
    assert "Artificial intelligence" in extraction.raw_text
    assert "Artificial intelligence" in extraction.pages[0].markdown


def test_pdf_ocr_handles_mixed_pdf(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(
        tmp_path / "mixed.pdf",
        pages=("Digital page with enough embedded text for extraction.", ""),
    )
    calls = _install_fake_tesseract(monkeypatch)

    extraction = extract_pdf(path, ocr=True)

    assert len(calls) == 1
    assert "Digital page" in extraction.pages[0].markdown
    assert extraction.pages[1].markdown == "OCR extracted text"
    assert "OCR extracted text" in extraction.raw_text


def test_pdf_ocr_requires_tesseract(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)

    with pytest.raises(ConversionError, match="Tesseract"):
        extract_pdf(path, ocr=True, ocr_engine="tesseract")


def test_pdf_ocr_auto_falls_back_to_rapidocr(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    calls = _install_fake_rapidocr(monkeypatch)

    extraction = extract_pdf(path, ocr=True)

    assert extraction.pages[0].markdown == "Rapid OCR text"
    assert "Rapid OCR text" in extraction.raw_text
    assert calls[0][0] == "init"
    assert calls[0][1]["Global.log_level"] == "error"
    assert calls[0][1]["Rec.lang_type"] == "en"
    assert calls[1][0] == "ocr"
    assert calls[1][1].startswith(b"\x89PNG")


def test_pdf_ocr_rapidocr_uses_v5_model_for_cyrillic(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    calls = _install_fake_rapidocr(monkeypatch)

    extraction = extract_pdf(path, ocr=True, ocr_lang="rus")

    assert extraction.pages[0].markdown == "Rapid OCR text"
    options = calls[0][1]
    assert options["Rec.lang_type"] == "cyrillic"
    assert options["Rec.ocr_version"].value == "PP-OCRv5"
    assert options["Rec.model_type"].value == "mobile"


def test_pdf_ocr_can_force_rapidocr_when_tesseract_installed(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    calls = _install_fake_rapidocr(monkeypatch)
    monkeypatch.setattr(
        "doc2ctx.extractors.pdf.shutil.which", lambda name: "/usr/bin/tesseract"
    )

    def fail_run(*args, **kwargs):
        raise AssertionError("Tesseract should not run when RapidOCR is forced")

    monkeypatch.setattr("doc2ctx.extractors.pdf.subprocess.run", fail_run)

    extraction = extract_pdf(path, ocr=True, ocr_engine="rapidocr")

    assert extraction.pages[0].markdown == "Rapid OCR text"
    assert calls[0][0] == "init"


def test_pdf_ocr_rejects_unknown_engine(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)

    with pytest.raises(ConversionError, match="unknown OCR engine"):
        extract_pdf(path, ocr=True, ocr_engine="nope")


def test_pdf_ocr_rapidocr_rejects_multiple_languages(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)

    with pytest.raises(ConversionError, match="one OCR language"):
        extract_pdf(path, ocr=True, ocr_lang="eng+ben")


def test_pdf_ocr_rapidocr_rejects_unsupported_language(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)

    with pytest.raises(ConversionError, match="does not support OCR language 'ben'"):
        extract_pdf(path, ocr=True, ocr_lang="ben")


def test_pdf_ocr_failure_includes_page_and_stderr(
    tmp_path, pdf_factory, monkeypatch
) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(
        monkeypatch, stdout=b"", stderr=b"Error opening data file\n", returncode=1
    )

    with pytest.raises(
        ConversionError, match="OCR failed on page 1: Error opening data file"
    ):
        extract_pdf(path, ocr=True)


def test_pdf_ocr_timeout_is_reported(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    monkeypatch.setattr(
        "doc2ctx.extractors.pdf.shutil.which", lambda name: "/usr/bin/tesseract"
    )

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 120)

    monkeypatch.setattr("doc2ctx.extractors.pdf.subprocess.run", fake_run)

    with pytest.raises(ConversionError, match="OCR failed on page 1: timed out"):
        extract_pdf(path, ocr=True)


def test_pdf_ocr_empty_output_warns(tmp_path, pdf_factory, monkeypatch) -> None:
    path = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(monkeypatch, stdout=b"", stderr=b"")

    extraction = extract_pdf(path, ocr=True)

    assert extraction.pages[0].markdown == ""
    assert any("OCR found no text on page(s) 1" in item for item in extraction.warnings)


def test_pdf_ocr_rejects_markitdown(tmp_path, pdf_factory) -> None:
    path = pdf_factory(tmp_path / "sample.pdf")

    with pytest.raises(ConversionError, match="OCR requires the pymupdf4llm"):
        extract_pdf(path, engine="markitdown", ocr=True)


def test_pdf_ocr_rejects_password_protected(tmp_path) -> None:
    import pymupdf

    path = tmp_path / "protected.pdf"
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "secret text")
    document.save(
        str(path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    document.close()

    with pytest.raises(ConversionError, match="password protected"):
        extract_pdf(path, ocr=True)


def test_pdf_ocr_real_tesseract(tmp_path, scanned_pdf_factory) -> None:
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract is not installed")
    path = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("HELLO OCR WORLD",))

    extraction = extract_pdf(path, ocr=True, ocr_engine="tesseract")

    assert "OCR" in extraction.raw_text.upper()
    assert extraction.pages[0].markdown.strip()


def test_pdf_ocr_real_rapidocr(tmp_path, scanned_pdf_factory) -> None:
    pytest.importorskip("rapidocr")
    path = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("HELLO OCR WORLD",))

    extraction = extract_pdf(path, ocr=True, ocr_engine="rapidocr")

    assert "OCR" in extraction.raw_text.upper()
    assert extraction.pages[0].markdown.strip()


def test_pdf_ocr_reports_page_progress(
    tmp_path, scanned_pdf_factory, monkeypatch
) -> None:
    path = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("", ""))
    _install_fake_tesseract(monkeypatch)
    stages: list[tuple[int, str]] = []

    extract_pdf(
        path,
        ocr=True,
        on_stage=lambda percent, label: stages.append((percent, label)),
    )

    assert stages == [(35, "OCR page 1/2"), (50, "OCR page 2/2")]


def test_pdf_ocr_progress_for_mixed_document(
    tmp_path, pdf_factory, scanned_pdf_factory, monkeypatch
) -> None:
    import pymupdf

    scan = scanned_pdf_factory(tmp_path / "scan.pdf", pages=("",))
    digital = pdf_factory(
        tmp_path / "digital.pdf",
        pages=("A digital page with enough embedded text to skip OCR entirely.",),
    )
    mixed = tmp_path / "mixed.pdf"
    output = pymupdf.open()
    for source in (scan, digital):
        with pymupdf.open(source) as document:
            output.insert_pdf(document)
    output.save(str(mixed))
    output.close()
    _install_fake_tesseract(monkeypatch)
    stages: list[tuple[int, str]] = []

    extract_pdf(
        mixed,
        ocr=True,
        on_stage=lambda percent, label: stages.append((percent, label)),
    )

    assert stages == [(50, "OCR page 1/1")]
