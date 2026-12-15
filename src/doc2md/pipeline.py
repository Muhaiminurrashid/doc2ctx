"""Single-file conversion pipeline: extract, render, count, write."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .cleaning import to_plain_text
from .extractors import extract
from .model import Extraction
from .render import render_markdown
from .tokens import DEFAULT_MODEL, count_tokens


@dataclass
class ConversionResult:
    source: Path
    output: Path
    extraction: Extraction
    markdown: str
    raw_tokens: int
    clean_tokens: int
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.extraction.pages)


def output_path_for(source: Path, as_text: bool = False) -> Path:
    return source.with_suffix(".txt" if as_text else ".md")


def convert_file(
    source: Path,
    *,
    as_text: bool = False,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    output: Path | None = None,
) -> ConversionResult:
    extraction = extract(source, pdf_engine=pdf_engine)
    markdown = render_markdown(extraction)
    if as_text:
        markdown = to_plain_text(markdown)

    destination = output or output_path_for(source, as_text)
    warnings = list(extraction.warnings)
    if markdown.strip():
        destination.write_text(markdown, encoding="utf-8")
    else:
        warnings.append("no text extracted; nothing written")

    return ConversionResult(
        source=source,
        output=destination,
        extraction=extraction,
        markdown=markdown,
        raw_tokens=count_tokens(extraction.raw_text, model),
        clean_tokens=count_tokens(markdown, model),
        warnings=warnings,
    )
