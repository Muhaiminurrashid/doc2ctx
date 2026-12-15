"""Conversion pipeline: extract, clean, render, count, write."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .cleaning import CleaningStats, clean_markdown, clean_pages, to_plain_text
from .extractors import extract
from .model import Extraction
from .render import render_pages
from .split import Section, count_pages, part_filename, split_sections
from .tokens import DEFAULT_MODEL, count_tokens


@dataclass
class PartResult:
    output: Path
    title: str
    tokens: int = 0
    pages: int = 0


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
    parts: list[PartResult] = field(default_factory=list)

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
    split: bool,
) -> ConversionResult:
    extraction = extract(source, pdf_engine=pdf_engine)
    pages, stats = clean_pages(extraction.pages, extraction.label)
    markdown = render_pages(pages, extraction.label)
    sections = split_sections(markdown) if split else []
    if as_text:
        markdown = to_plain_text(markdown)
        sections = [
            Section(section.title, to_plain_text(section.markdown))
            for section in sections
        ]

    destination = output or output_path_for(source, as_text)
    warnings = list(extraction.warnings)
    parts: list[PartResult] = []

    if write:
        if not markdown.strip():
            warnings.append("no text extracted; nothing written")
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            if sections:
                destination.unlink(missing_ok=True)
                for index, section in enumerate(sections, start=1):
                    filename = part_filename(
                        destination.stem, index, section.title, destination.suffix
                    )
                    part_path = destination.parent / filename
                    part_markdown = clean_markdown(section.markdown)
                    part_path.write_text(part_markdown, encoding="utf-8")
                    parts.append(
                        PartResult(
                            output=part_path,
                            title=section.title,
                            tokens=count_tokens(part_markdown, model),
                            pages=count_pages(part_markdown),
                        )
                    )
            else:
                destination.write_text(markdown, encoding="utf-8")

    return ConversionResult(
        source=source,
        output=destination,
        extraction=extraction,
        markdown=markdown,
        raw_tokens=count_tokens(extraction.raw_text, model),
        clean_tokens=count_tokens(markdown, model),
        stats=stats,
        warnings=warnings,
        parts=parts,
    )


def convert_file(
    source: Path,
    *,
    as_text: bool = False,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    output: Path | None = None,
    split: bool = False,
) -> ConversionResult:
    return _build(
        source,
        as_text=as_text,
        pdf_engine=pdf_engine,
        model=model,
        output=output,
        write=True,
        split=split,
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
        split=False,
    )
