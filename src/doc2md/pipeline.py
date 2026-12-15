"""Conversion pipeline: extract, clean, render, count, write."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .cleaning import CleaningStats, clean_pages, to_plain_text
from .extractors import extract
from .model import Extraction
from .render import render_pages
from .tokens import DEFAULT_MODEL, count_tokens


@dataclass
class ConversionResult:
    source: Path
    output: Path
    extraction: Extraction
    markdown: str
    raw_tokens: int
    clean_tokens: int
    stats: CleaningStats = field(default_factory=CleaningStats)
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.extraction.pages)


def output_path_for(source: Path, as_text: bool = False) -> Path:
    return source.with_suffix(".txt" if as_text else ".md")


def _build(
    source: Path,
    *,
    as_text: bool,
    pdf_engine: str,
    model: str,
    output: Path | None,
    write: bool,
) -> ConversionResult:
    extraction = extract(source, pdf_engine=pdf_engine)
    pages, stats = clean_pages(extraction.pages, extraction.label)
    markdown = render_pages(pages, extraction.label)
    if as_text:
        markdown = to_plain_text(markdown)

    destination = output or output_path_for(source, as_text)
    warnings = list(extraction.warnings)
    if write:
        if markdown.strip():
            destination.parent.mkdir(parents=True, exist_ok=True)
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
        stats=stats,
        warnings=warnings,
    )


def convert_file(
    source: Path,
    *,
    as_text: bool = False,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    output: Path | None = None,
) -> ConversionResult:
    return _build(
        source,
        as_text=as_text,
        pdf_engine=pdf_engine,
        model=model,
        output=output,
        write=True,
    )


def analyze_file(
    source: Path,
    *,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
) -> ConversionResult:
    """Extract and clean without writing anything (used by ``summary``)."""
    return _build(
        source,
        as_text=False,
        pdf_engine=pdf_engine,
        model=model,
        output=None,
        write=False,
    )
