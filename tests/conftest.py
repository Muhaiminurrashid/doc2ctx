"""Shared fixtures: generated documents and CLI helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture(autouse=True)
def _disable_auto_update(monkeypatch) -> None:
    monkeypatch.setenv("DOC2CTX_NO_UPDATE", "1")


def make_docx(
    path: Path,
    *,
    title: str | None = "Sample Document",
    sections: tuple[str, ...] = ("Alpha", "Beta"),
    table: bool = False,
    empty: bool = False,
) -> Path:
    """Create a small DOCX with headings, body text, lists and an optional table."""
    from docx import Document

    path.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    if empty:
        document.save(str(path))
        return path

    if title:
        document.add_heading(title, level=0)

    for section in sections:
        document.add_heading(section, level=1)
        document.add_paragraph(f"{section} body text with enough words to count.")
        document.add_paragraph("First bullet", style="List Bullet")
        document.add_paragraph("Nested bullet", style="List Bullet 2")

    if table:
        rows = document.add_table(rows=2, cols=2)
        rows.cell(0, 0).text = "Name"
        rows.cell(0, 1).text = "Value"
        rows.cell(1, 0).text = "Alpha"
        rows.cell(1, 1).text = "One"

    document.save(str(path))
    return path


def make_pptx(
    path: Path,
    *,
    slides: tuple[str, ...] = ("First Slide", "Second Slide"),
    notes: str = "",
    table: bool = False,
    empty: bool = False,
) -> Path:
    """Create a small PPTX with titled slides, bullets and optional table/notes."""
    from pptx import Presentation
    from pptx.util import Inches

    path.parent.mkdir(parents=True, exist_ok=True)
    presentation = Presentation()
    if empty:
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        presentation.save(str(path))
        return path

    for index, title in enumerate(slides):
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        slide.shapes.title.text = title

        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(2))
        frame = box.text_frame
        first = frame.paragraphs[0]
        first.text = f"{title} bullet"
        first.level = 0
        nested = frame.add_paragraph()
        nested.text = "Nested bullet"
        nested.level = 1

        if table and index == 0:
            shape = slide.shapes.add_table(
                2, 2, Inches(1), Inches(4), Inches(4), Inches(1)
            )
            shape.table.cell(0, 0).text = "Name"
            shape.table.cell(0, 1).text = "Value"
            shape.table.cell(1, 0).text = "Alpha"
            shape.table.cell(1, 1).text = "One"

        if notes:
            slide.notes_slide.notes_text_frame.text = notes

    presentation.save(str(path))
    return path


def make_pdf(
    path: Path,
    *,
    pages: tuple[str, ...] = (
        "Artificial intelligence introduction and definitions.",
        "Expert systems store knowledge and make inferences.",
    ),
) -> Path:
    """Create a small text PDF with PyMuPDF."""
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text, fontsize=12)
    document.save(str(path))
    document.close()
    return path


@pytest.fixture
def docx_factory():
    return make_docx


@pytest.fixture
def pptx_factory():
    return make_pptx


@pytest.fixture
def pdf_factory():
    return make_pdf


def make_scanned_pdf(
    path: Path,
    *,
    pages: tuple[str, ...] = ("Scanned OCR test line",),
) -> Path:
    """Create an image-only PDF with no text layer, using PyMuPDF only."""
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for text in pages:
        source = pymupdf.open()
        source_page = source.new_page(width=595, height=842)
        if text:
            source_page.insert_text((72, 100), text, fontsize=20)
        png = source_page.get_pixmap(
            dpi=200, colorspace=pymupdf.csRGB, alpha=False
        ).tobytes("png")
        source.close()
        page = document.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=png)
    document.save(str(path), garbage=3, deflate=True)
    document.close()
    return path


@pytest.fixture
def scanned_pdf_factory():
    return make_scanned_pdf
