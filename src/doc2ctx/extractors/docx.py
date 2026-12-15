"""DOCX extraction: headings, nested lists, tables and image placeholders."""

from __future__ import annotations

from pathlib import Path

from ..model import ConversionError, Extraction, Page

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


def _heading_level(paragraph) -> int:
    style = (paragraph.style.name or "").lower()
    if style == "title":
        return 1
    if style.startswith("heading"):
        digits = "".join(ch for ch in style if ch.isdigit())
        return int(digits) if digits else 1
    return 0


def _list_level(paragraph) -> int | None:
    style = (paragraph.style.name or "").lower()
    ppr = paragraph._p.pPr
    numbered = ppr is not None and ppr.numPr is not None
    if not numbered and "list" not in style:
        return None
    if numbered and ppr.numPr.ilvl is not None:
        return int(ppr.numPr.ilvl.val)

    digits = "".join(ch for ch in style if ch.isdigit())
    if digits:
        return max(0, int(digits) - 1)
    return 0


def _has_image(paragraph) -> bool:
    xml = paragraph._p.xml
    return "graphicData" in xml or "<w:pict" in xml


def _paragraph_markdown(paragraph) -> tuple[str, str] | None:
    """Return (kind, markdown) so list items can be joined without blank lines."""
    text = paragraph.text.strip()
    if not text:
        return ("image", "![figure]") if _has_image(paragraph) else None

    level = _heading_level(paragraph)
    if level:
        return ("heading", f"{'#' * min(level, 6)} {text}")

    list_level = _list_level(paragraph)
    if list_level is not None:
        return ("list", "  " * list_level + f"- {text}")

    if _has_image(paragraph):
        return ("image", f"{text}\n\n![figure]")
    return ("paragraph", text)


def _join_blocks(blocks: list[tuple[str, str]]) -> str:
    out: list[str] = []
    previous_kind = ""
    for kind, text in blocks:
        if kind == "list" and previous_kind == "list":
            out[-1] = out[-1] + "\n" + text
        else:
            out.append(text)
        previous_kind = kind
    return "\n\n".join(out)


def extract_docx(path: Path) -> Extraction:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:  # pragma: no cover - dependency issue
        raise ConversionError("python-docx is not installed") from exc

    try:
        document = Document(str(path))
    except Exception as exc:
        raise ConversionError(f"cannot open DOCX ({exc})") from exc

    blocks: list[tuple[str, str]] = []
    raw_parts: list[str] = []

    for element in document.element.body.iterchildren():
        if element.tag == f"{W_NS}p":
            paragraph = Paragraph(element, document)
            raw_parts.append(paragraph.text)
            markdown = _paragraph_markdown(paragraph)
            if markdown:
                blocks.append(markdown)
        elif element.tag == f"{W_NS}tbl":
            table = Table(element, document)
            raw_parts.append(
                "\n".join(cell.text for row in table.rows for cell in row.cells)
            )
            markdown = _table_markdown(table)
            if markdown:
                blocks.append(("table", markdown))

    page = Page(1, _join_blocks(blocks))
    return Extraction(
        pages=[page], raw_text="\n".join(raw_parts), label="page", warnings=[]
    )
