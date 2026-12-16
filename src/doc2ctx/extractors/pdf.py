"""PDF extraction with a choice of engines and optional OCR.

``pymupdf4llm`` is the default because it keeps per-page chunks (so we can add
page markers) and emits Markdown headings/tables. ``markitdown`` is kept as a
fallback engine. With ``--ocr``, pages that contain little or no embedded text
are rasterized with PyMuPDF and passed through Tesseract.
"""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..model import ConversionError, Extraction, Page

SCANNED_MIN_CHARS = 30
OCR_SPARSE_TEXT_CHARS = 120
OCR_IMAGE_COVERAGE = 0.5
OCR_DPI = 200
OCR_TIMEOUT = 120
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


def _page_texts(path: Path) -> list[str]:
    doc = _open_doc(path)
    try:
        if doc.needs_pass:
            raise ConversionError("PDF is password protected")
        return [page.get_text("text") for page in doc]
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
    options = {"page_chunks": True, "show_progress": False}
    try:
        from pymupdf4llm.ocr import OCRMode
    except ImportError:
        pass
    else:
        options["use_ocr"] = OCRMode.NEVER
    try:
        import pymupdf

        pymupdf.set_messages(stream=sink)
        with contextlib.redirect_stdout(sink):
            chunks = pymupdf4llm.to_markdown(str(path), **options)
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


def _find_tesseract() -> str:
    found = shutil.which("tesseract")
    if found is None:
        raise ConversionError(
            "OCR needs Tesseract; install it and make sure `tesseract` is on PATH"
        )
    return found


def _run_tesseract(tesseract: str, png: bytes, lang: str) -> str:
    command = [
        tesseract,
        "stdin",
        "stdout",
        "-l",
        lang,
        "--psm",
        "3",
        "--oem",
        "1",
        "--dpi",
        str(OCR_DPI),
    ]
    try:
        proc = subprocess.run(
            command,
            input=png,
            capture_output=True,
            timeout=OCR_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConversionError(f"timed out after {OCR_TIMEOUT}s") from exc
    except OSError as exc:
        raise ConversionError(f"could not run Tesseract ({exc})") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", "replace").strip()
        detail = stderr.splitlines()[-1] if stderr else f"exit code {proc.returncode}"
        raise ConversionError(detail)

    return (proc.stdout or b"").decode("utf-8", "replace").replace("\f", "").strip()


def _image_coverage(page) -> float:
    rect = page.rect
    area = rect.width * rect.height
    if area <= 0:
        return 0.0
    covered = 0.0
    try:
        images = page.get_image_info()
    except Exception:
        return 0.0
    for info in images:
        try:
            x0, y0, x1, y1 = info["bbox"]
        except (KeyError, TypeError, ValueError):
            continue
        width = max(0.0, min(x1, rect.x1) - max(x0, rect.x0))
        height = max(0.0, min(y1, rect.y1) - max(y0, rect.y0))
        covered += width * height
    return min(1.0, covered / area)


def _page_needs_ocr(page, text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < SCANNED_MIN_CHARS:
        return True
    if len(stripped) >= OCR_SPARSE_TEXT_CHARS:
        return False
    return _image_coverage(page) >= OCR_IMAGE_COVERAGE


def _ocr_page(page, tesseract: str, lang: str, number: int) -> str:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - dependency issue
        raise ConversionError("PyMuPDF is not installed") from exc

    try:
        pixmap = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB, alpha=False)
        png = pixmap.tobytes("png")
    except Exception as exc:
        raise ConversionError(f"cannot rasterize page {number} ({exc})") from exc

    try:
        return _run_tesseract(tesseract, png, lang)
    except ConversionError as exc:
        raise ConversionError(f"OCR failed on page {number}: {exc}") from exc


def _apply_ocr(
    path: Path, pages: list[Page], raw_pages: list[str], lang: str
) -> tuple[list[Page], str, list[str]]:
    lang = lang.strip()
    if not lang:
        raise ConversionError("OCR language must not be empty")

    doc = _open_doc(path)
    try:
        if doc.needs_pass:
            raise ConversionError("PDF is password protected")

        by_number = {page.number: page for page in pages}
        out_pages: list[Page] = []
        raw_parts = list(raw_pages)
        tesseract: str | None = None
        empty_pages: list[int] = []

        for index in range(doc.page_count):
            number = index + 1
            native_raw = raw_parts[index] if index < len(raw_parts) else ""
            native = native_raw.strip()
            native_page = by_number.get(number)
            if native_page is None and index < len(pages):
                native_page = pages[index]

            page = None
            if len(native) < OCR_SPARSE_TEXT_CHARS:
                page = doc.load_page(index)
                needs_ocr = _page_needs_ocr(page, native)
            else:
                needs_ocr = False

            if not needs_ocr:
                if native_page is None:
                    native_page = Page(number, native)
                out_pages.append(native_page)
                continue

            if tesseract is None:
                tesseract = _find_tesseract()
            if page is None:
                page = doc.load_page(index)
            text = _ocr_page(page, tesseract, lang, number)
            if not text.strip() and native:
                fallback = native_page or Page(number, native)
                if not fallback.markdown.strip():
                    fallback = Page(number, native)
                out_pages.append(fallback)
            else:
                if index < len(raw_parts):
                    raw_parts[index] = text
                else:
                    raw_parts.extend([""] * (index - len(raw_parts)))
                    raw_parts.append(text)
                out_pages.append(Page(number, text))
            if not text.strip():
                empty_pages.append(number)
    finally:
        doc.close()

    warnings: list[str] = []
    if empty_pages:
        shown = ", ".join(str(number) for number in empty_pages[:10])
        if len(empty_pages) > 10:
            shown += f", ... ({len(empty_pages)} pages)"
        warnings.append(f"OCR found no text on page(s) {shown}")
    return out_pages, "\n\n".join(raw_parts), warnings


def extract_pdf(
    path: Path,
    engine: str = "auto",
    ocr: bool = False,
    ocr_lang: str = "eng",
) -> Extraction:
    if engine == "auto":
        engine = "pymupdf4llm"
    if engine not in ("markitdown", "pymupdf4llm"):
        raise ConversionError(f"unknown PDF engine: {engine}")
    if ocr and engine == "markitdown":
        raise ConversionError("OCR requires the pymupdf4llm PDF engine")

    raw_pages = _page_texts(path)
    total = len(raw_pages)
    raw = "\n\n".join(raw_pages)
    warnings: list[str] = []

    if engine == "markitdown":
        pages = _extract_markitdown(path)
    else:
        pages = _extract_pymupdf4llm(path)

    if ocr:
        pages, raw, ocr_warnings = _apply_ocr(path, pages, raw_pages, ocr_lang)
        warnings.extend(ocr_warnings)
        chars = len(raw.strip())
        if total and chars / total < SCANNED_MIN_CHARS:
            warnings.append(
                f"little or no text found after OCR ({chars} chars over {total} "
                "pages); check the Tesseract language pack or OCR quality"
            )
    else:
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
