"""PPTX extraction: slide titles as headings, bullets, tables, speaker notes."""

from __future__ import annotations

from pathlib import Path

from ..model import ConversionError, Extraction, Page


def _table_markdown(table) -> str:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        rows.append(cells)
    if not rows:
        return ""

    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    header = "| " + " | ".join(rows[0]) + " |"
    divider = "| " + " | ".join("---" for _ in range(width)) + " |"
    body = ["| " + " | ".join(row) + " |" for row in rows[1:]]
    return "\n".join([header, divider, *body])


def _shape_text(shape) -> list[str]:
    lines: list[str] = []
    if not getattr(shape, "has_text_frame", False):
        return lines
    for paragraph in shape.text_frame.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        level = paragraph.level or 0
        lines.append("  " * level + f"- {text}")
    return lines


def _is_title_shape(shape) -> bool:
    from pptx.enum.shapes import PP_PLACEHOLDER

    if not getattr(shape, "is_placeholder", False):
        return False
    kind = shape.placeholder_format.type
    return kind in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)


def _slide_markdown(slide, number: int) -> str:
    title_shape = slide.shapes.title
    title = ""
    if title_shape is not None and title_shape.has_text_frame:
        title = title_shape.text.strip().replace("\n", " ")

    text_lines: list[str] = []
    blocks: list[str] = []
    for shape in slide.shapes:
        if _is_title_shape(shape):
            continue
        if getattr(shape, "has_table", False):
            table = _table_markdown(shape.table)
            if table:
                blocks.append(table)
            continue
        if shape.shape_type == 13 or getattr(shape, "image", None) is not None:
            blocks.append("![figure]")
            continue
        text_lines.extend(_shape_text(shape))

    chunks: list[str] = []
    if text_lines:
        chunks.append("\n".join(text_lines))
    chunks.extend(blocks)
    body = "\n\n".join(chunks)

    notes = ""
    if slide.has_notes_slide:
        notes = slide.notes_slide.notes_text_frame.text.strip()

    if not title and not body and not notes:
        return ""

    if title:
        parts = [f"## {title}"]
    else:
        parts = [f"## Slide {number}"]
    if body:
        parts.append(body)
    if notes:
        parts.append(f"> **Speaker notes:** {notes}")

    return "\n\n".join(parts)


def extract_pptx(path: Path) -> Extraction:
    try:
        from pptx import Presentation
    except ImportError as exc:  # pragma: no cover - dependency issue
        raise ConversionError("python-pptx is not installed") from exc

    try:
        presentation = Presentation(str(path))
    except Exception as exc:
        raise ConversionError(f"cannot open PPTX ({exc})") from exc

    pages: list[Page] = []
    raw_parts: list[str] = []
    for number, slide in enumerate(presentation.slides, start=1):
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                raw_parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False):
                raw_parts.append(
                    "\n".join(
                        cell.text for row in shape.table.rows for cell in row.cells
                    )
                )
        if slide.has_notes_slide:
            raw_parts.append(slide.notes_slide.notes_text_frame.text)
        pages.append(Page(number, _slide_markdown(slide, number)))

    return Extraction(
        pages=pages, raw_text="\n".join(raw_parts), label="slide", warnings=[]
    )
