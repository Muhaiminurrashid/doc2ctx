"""PDF extraction with a choice of engines and optional OCR.

``pymupdf4llm`` is the default because it keeps per-page chunks (so we can add
page markers) and emits Markdown headings/tables. ``markitdown`` is kept as a
fallback engine. With ``--ocr``, pages that contain little or no embedded text
are rasterized with PyMuPDF and read with Tesseract or RapidOCR.
"""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ..model import ConversionError, Extraction, Page

SCANNED_MIN_CHARS = 30
OCR_SPARSE_TEXT_CHARS = 120
OCR_IMAGE_COVERAGE = 0.5
OCR_DPI = 200
OCR_TIMEOUT = 120
IMAGE_LINK = re.compile(r"!\[[^\]]*\]\([^)]*\)")
OCR_ENGINES = ("auto", "tesseract", "rapidocr")

RAPIDOCR_V6_LANGS = {
    "af",
    "az",
    "bs",
    "ca",
    "ch",
    "chinese_cht",
    "cs",
    "cy",
    "da",
    "de",
    "en",
    "es",
    "et",
    "eu",
    "fi",
    "fr",
    "ga",
    "gl",
    "hr",
    "hu",
    "id",
    "is",
    "it",
    "japan",
    "ku",
    "la",
    "lb",
    "lt",
    "lv",
    "mi",
    "ms",
    "mt",
    "nl",
    "no",
    "oc",
    "pl",
    "pt",
    "qu",
    "rm",
    "ro",
    "rs_latin",
    "sk",
    "sl",
    "sq",
    "sv",
    "sw",
    "tl",
    "tr",
    "uz",
    "vi",
}
RAPIDOCR_V5_LANGS = {
    "arabic",
    "cyrillic",
    "devanagari",
    "el",
    "korean",
    "ta",
    "te",
    "th",
}
RAPIDOCR_LANG_MAP = {
    "afr": "af",
    "ara": "arabic",
    "aze": "az",
    "bel": "cyrillic",
    "bos": "bs",
    "bul": "cyrillic",
    "cat": "ca",
    "ces": "cs",
    "chi_sim": "ch",
    "chi_tra": "chinese_cht",
    "cym": "cy",
    "dan": "da",
    "deu": "de",
    "ell": "el",
    "eng": "en",
    "est": "et",
    "eus": "eu",
    "fin": "fi",
    "fra": "fr",
    "gle": "ga",
    "glg": "gl",
    "hin": "devanagari",
    "hrv": "hr",
    "hun": "hu",
    "ind": "id",
    "isl": "is",
    "ita": "it",
    "jpn": "japan",
    "kaz": "cyrillic",
    "kor": "korean",
    "kur": "ku",
    "lat": "la",
    "lav": "lv",
    "lit": "lt",
    "ltz": "lb",
    "mar": "devanagari",
    "mkd": "cyrillic",
    "mlt": "mt",
    "mon": "cyrillic",
    "mri": "mi",
    "msa": "ms",
    "nep": "devanagari",
    "nld": "nl",
    "nor": "no",
    "oci": "oc",
    "pol": "pl",
    "por": "pt",
    "que": "qu",
    "roh": "rm",
    "ron": "ro",
    "rus": "cyrillic",
    "san": "devanagari",
    "slk": "sk",
    "slv": "sl",
    "spa": "es",
    "sqi": "sq",
    "srp": "cyrillic",
    "srp_latn": "rs_latin",
    "swa": "sw",
    "swe": "sv",
    "tam": "ta",
    "tel": "te",
    "tgl": "tl",
    "tha": "th",
    "tur": "tr",
    "ukr": "cyrillic",
    "uzb": "uz",
    "vie": "vi",
}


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


def _rapidocr_options(lang: str) -> dict[str, str]:
    codes = [part.strip().lower() for part in lang.split("+") if part.strip()]
    if len(codes) != 1:
        raise ConversionError(
            "RapidOCR supports one OCR language at a time; "
            "install Tesseract for multi-language OCR"
        )
    requested = codes[0]
    rapid_lang = RAPIDOCR_LANG_MAP.get(requested, requested)
    if rapid_lang in RAPIDOCR_V6_LANGS:
        return {
            "Global.log_level": "error",
            "Rec.lang_type": rapid_lang,
            "Rec.ocr_version": "PP-OCRv6",
            "Rec.model_type": "small",
        }
    if rapid_lang in RAPIDOCR_V5_LANGS:
        return {
            "Global.log_level": "error",
            "Rec.lang_type": rapid_lang,
            "Rec.ocr_version": "PP-OCRv5",
            "Rec.model_type": "mobile",
        }
    raise ConversionError(
        f"RapidOCR does not support OCR language '{requested}'; "
        "install Tesseract or choose another --ocr-lang"
    )


def _create_rapidocr(lang: str):
    options = _rapidocr_options(lang)
    try:
        from rapidocr import ModelType, OCRVersion, RapidOCR
    except ImportError as exc:
        raise ConversionError(
            "RapidOCR is not installed; reinstall doc2ctx with its default dependencies"
        ) from exc
    options["Rec.ocr_version"] = OCRVersion(options["Rec.ocr_version"])
    options["Rec.model_type"] = ModelType(options["Rec.model_type"])
    try:
        return RapidOCR(params=options)
    except Exception as exc:
        raise ConversionError(f"could not initialise RapidOCR ({exc})") from exc


def _run_rapidocr(engine, png: bytes) -> str:
    try:
        result = engine(png)
    except Exception as exc:
        raise ConversionError(f"RapidOCR failed ({exc})") from exc
    texts = getattr(result, "txts", None) or ()
    lines = []
    for text in texts:
        value = str(text).strip()
        if value:
            lines.append(value)
    return "\n".join(lines)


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


def _rasterize_page(page, number: int) -> bytes:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - dependency issue
        raise ConversionError("PyMuPDF is not installed") from exc

    try:
        pixmap = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB, alpha=False)
        return pixmap.tobytes("png")
    except Exception as exc:
        raise ConversionError(f"cannot rasterize page {number} ({exc})") from exc


def _ocr_page(page, tesseract: str, lang: str, number: int) -> str:
    png = _rasterize_page(page, number)
    try:
        return _run_tesseract(tesseract, png, lang)
    except ConversionError as exc:
        raise ConversionError(f"OCR failed on page {number}: {exc}") from exc


def _rapidocr_page(page, engine, number: int) -> str:
    png = _rasterize_page(page, number)
    try:
        return _run_rapidocr(engine, png)
    except ConversionError as exc:
        raise ConversionError(f"OCR failed on page {number}: {exc}") from exc


def _select_ocr_engine(engine: str) -> str:
    if engine == "auto":
        return "tesseract" if shutil.which("tesseract") is not None else "rapidocr"
    return engine


def _apply_ocr(
    path: Path,
    pages: list[Page],
    raw_pages: list[str],
    lang: str,
    ocr_engine: str = "auto",
    on_stage: Callable[[int, str], None] | None = None,
) -> tuple[list[Page], str, list[str]]:
    lang = lang.strip()
    if not lang:
        raise ConversionError("OCR language must not be empty")
    ocr_engine = ocr_engine.strip().lower()
    if ocr_engine not in OCR_ENGINES:
        raise ConversionError(f"unknown OCR engine: {ocr_engine}")

    doc = _open_doc(path)
    try:
        if doc.needs_pass:
            raise ConversionError("PDF is password protected")

        by_number = {page.number: page for page in pages}
        out_pages: list[Page] = []
        raw_parts = list(raw_pages)
        backend_name: str | None = None
        tesseract: str | None = None
        rapidocr = None
        empty_pages: list[int] = []

        ocr_indexes: set[int] = set()
        for index in range(doc.page_count):
            native_raw = raw_parts[index] if index < len(raw_parts) else ""
            native = native_raw.strip()
            if len(native) >= OCR_SPARSE_TEXT_CHARS:
                continue
            page = doc.load_page(index)
            if _page_needs_ocr(page, native):
                ocr_indexes.add(index)
        ocr_total = len(ocr_indexes)
        ocr_completed = 0

        for index in range(doc.page_count):
            number = index + 1
            native_raw = raw_parts[index] if index < len(raw_parts) else ""
            native = native_raw.strip()
            native_page = by_number.get(number)
            if native_page is None and index < len(pages):
                native_page = pages[index]

            if index not in ocr_indexes:
                if native_page is None:
                    native_page = Page(number, native)
                out_pages.append(native_page)
                continue

            if backend_name is None:
                backend_name = _select_ocr_engine(ocr_engine)
                if backend_name == "tesseract":
                    tesseract = _find_tesseract()
                else:
                    rapidocr = _create_rapidocr(lang)
            page = doc.load_page(index)
            if backend_name == "tesseract":
                text = _ocr_page(page, tesseract, lang, number)
            else:
                text = _rapidocr_page(page, rapidocr, number)
            ocr_completed += 1
            if on_stage is not None and ocr_total:
                with contextlib.suppress(Exception):
                    on_stage(
                        20 + int(30 * ocr_completed / ocr_total),
                        f"OCR page {ocr_completed}/{ocr_total}",
                    )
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
    ocr_engine: str = "auto",
    on_stage: Callable[[int, str], None] | None = None,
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
        pages, raw, ocr_warnings = _apply_ocr(
            path,
            pages,
            raw_pages,
            ocr_lang,
            ocr_engine=ocr_engine,
            on_stage=on_stage,
        )
        warnings.extend(ocr_warnings)
        chars = len(raw.strip())
        if total and chars / total < SCANNED_MIN_CHARS:
            warnings.append(
                f"little or no text found after OCR ({chars} chars over {total} "
                "pages); check the OCR language and quality"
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
