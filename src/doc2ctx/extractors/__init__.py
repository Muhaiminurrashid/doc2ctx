"""Pick the right extractor for a file."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..model import ConversionError, Extraction

SUPPORTED = {".pdf", ".pptx", ".docx"}
LEGACY = {".ppt", ".doc"}
ALL_SUFFIXES = SUPPORTED | LEGACY


def extract(
    path: Path,
    pdf_engine: str = "auto",
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
    on_stage: Callable[[int, str], None] | None = None,
) -> Extraction:
    """Extract a document into per-page Markdown.

    Heavy imports live inside the branches so converting a DOCX does not pull
    in PyMuPDF and vice versa.
    """
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        from .pdf import extract_pdf

        return extract_pdf(
            path,
            engine=pdf_engine,
            ocr=ocr,
            ocr_lang=ocr_lang,
            ocr_engine=ocr_engine,
            on_stage=on_stage,
        )

    if suffix == ".pptx":
        from .pptx import extract_pptx

        return extract_pptx(path)

    if suffix == ".docx":
        from .docx import extract_docx

        return extract_docx(path)

    if suffix in LEGACY:
        from .legacy import extract_legacy

        return extract_legacy(path)

    raise ConversionError(f"unsupported file type: {suffix or '(none)'}")
