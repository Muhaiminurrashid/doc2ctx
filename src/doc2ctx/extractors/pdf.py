"""PDF extraction with a choice of engines.

``pymupdf4llm`` is the default because it keeps per-page chunks (so we can add
page markers) and emits Markdown headings/tables. ``markitdown`` is kept as a
fallback engine.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
from pathlib import Path

from ..model import ConversionError, Extraction, Page

SCANNED_MIN_CHARS = 30
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def _open_doc(path: Path):
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - dependency issue
        raise ConversionError("PyMuPDF is not installed") from exc

    try:
        return pymupdf.open(str(path))
    except Exception as exc:
        raise ConversionError(f"cannot open PDF ({exc})") from exc


def _raw_text(path: Path) -> str:
    doc = _open_doc(path)
    try:
        if doc.needs_pass:
            raise ConversionError("PDF is password protected")
        return "\n\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()


def _page_count(path: Path) -> int:
    doc = _open_doc(path)
    try:
        return doc.page_count
    finally:
        doc.close()


def _replace_images(text: str, number: int) -> str:
    """Turn embedded image links into a readable placeholder."""
    return IMAGE_LINK.sub(f"![page {number} figure]", text)


def _extract_pymupdf4llm(path: Path) -> list[Page]:
    try:
        import pymupdf4llm
    except ImportError as exc:
        raise ConversionError("pymupdf4llm is not installed") from exc

    sink = io.StringIO()
    try:
        import pymupdf

        pymupdf.set_messages(stream=sink)
        with contextlib.redirect_stdout(sink):
            chunks = pymupdf4llm.to_markdown(
                str(path), page_chunks=True, show_progress=False
            )
    except Exception as exc:
        raise ConversionError(f"pymupdf4llm failed ({exc})") from exc
    finally:
        try:
            import pymupdf

            pymupdf.set_messages(stream=sys.stderr)
        except Exception:  # pragma: no cover - best effort restore
            pass

    pages: list[Page] = []
    for index, chunk in enumerate(chunks):
        meta = chunk.get("metadata") or {}
        raw_number = meta.get("page", index)
        number = int(raw_number) + 1 if int(raw_number) == index else int(raw_number)
        text = (chunk.get("text") or "").strip()
        pages.append(Page(number, _replace_images(text, number)))
    return pages


def _extract_markitdown(path: Path) -> list[Page]:
    try:
        from markitdown import MarkItDown
    except ImportError as exc:
        raise ConversionError("markitdown is not installed") from exc

    try:
        result = MarkItDown().convert(str(path))
    except Exception as exc:
        raise ConversionError(f"markitdown failed ({exc})") from exc

    text = (result.text_content or "").strip()
    if not text:
        return []
    return [Page(1, text)]


def extract_pdf(path: Path, engine: str = "auto") -> Extraction:
    if engine == "auto":
        engine = "pymupdf4llm"

    raw = _raw_text(path)
    warnings: list[str] = []

    if engine == "markitdown":
        pages = _extract_markitdown(path)
    elif engine == "pymupdf4llm":
        pages = _extract_pymupdf4llm(path)
    else:
        raise ConversionError(f"unknown PDF engine: {engine}")

    total = _page_count(path)
    chars = len(raw.strip())
    if total and chars / total < SCANNED_MIN_CHARS:
        warnings.append(
            f"little or no text found ({chars} chars over {total} pages); "
            "this looks scanned and needs OCR"
        )

    if engine == "markitdown" and len(pages) == 1 and total > 1:
        warnings.append(
            f"markitdown does not preserve page boundaries; {total} pages merged"
        )

    return Extraction(pages=pages, raw_text=raw, label="page", warnings=warnings)
