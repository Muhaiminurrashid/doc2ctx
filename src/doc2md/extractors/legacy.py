"""Old .ppt/.doc files: convert to OOXML with LibreOffice, then reuse parsers."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ..model import ConversionError, Extraction

TARGETS = {".ppt": "pptx", ".doc": "docx"}


def _soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def extract_legacy(path: Path) -> Extraction:
    suffix = path.suffix.lower()
    target = TARGETS.get(suffix)
    if target is None:
        raise ConversionError(f"unsupported legacy type: {suffix}")

    soffice = _soffice()
    if soffice is None:
        raise ConversionError(
            f"{suffix} needs LibreOffice; install it or save the file as .{target}"
        )

    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run(
                [
                    soffice,
                    "--headless",
                    "--convert-to",
                    target,
                    "--outdir",
                    tmp,
                    str(path),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ConversionError(f"LibreOffice conversion failed ({exc})") from exc

        converted = Path(tmp) / f"{path.stem}.{target}"
        if not converted.exists():
            raise ConversionError("LibreOffice produced no output")

        from .docx import extract_docx
        from .pptx import extract_pptx

        if target == "docx":
            return extract_docx(converted)
        return extract_pptx(converted)
