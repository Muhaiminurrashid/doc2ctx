"""Conversion pipeline: extract, clean, render, count, write."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .cleaning import CleaningStats, clean_markdown, clean_pages, to_plain_text
from .extractors import extract
from .model import ConversionError, Extraction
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


def _check_overwrites(paths: list[Path], *, force: bool) -> None:
    if force:
        return
    conflicts = [path for path in paths if path.exists()]
    if conflicts:
        joined = ", ".join(str(path) for path in conflicts)
        raise ConversionError(f"output exists: {joined}; use --force to overwrite")


def _build(
    source: Path,
    *,
    as_text: bool,
    pdf_engine: str,
    model: str,
    ocr: bool,
    ocr_lang: str,
    ocr_engine: str,
    output: Path | None,
    write: bool,
    split: bool,
    force: bool = False,
) -> ConversionResult:
    extraction = extract(
        source,
        pdf_engine=pdf_engine,
        ocr=ocr,
        ocr_lang=ocr_lang,
        ocr_engine=ocr_engine,
    )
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
            part_targets: list[tuple[Section, Path]] = []
            for index, section in enumerate(sections, start=1):
                filename = part_filename(
                    destination.stem, index, section.title, destination.suffix
                )
                part_targets.append((section, destination.parent / filename))
            targets = [destination, *(path for _, path in part_targets)]
            _check_overwrites(targets, force=force)

            destination.parent.mkdir(parents=True, exist_ok=True)
            if part_targets:
                destination.unlink(missing_ok=True)
                for section, part_path in part_targets:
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
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
    output: Path | None = None,
    split: bool = False,
    force: bool = False,
) -> ConversionResult:
    return _build(
        source,
        as_text=as_text,
        pdf_engine=pdf_engine,
        model=model,
        ocr=ocr,
        ocr_lang=ocr_lang,
        ocr_engine=ocr_engine,
        output=output,
        write=True,
        split=split,
        force=force,
    )


def analyze_file(
    source: Path,
    *,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
) -> ConversionResult:
    """Extract and clean without writing anything (used by ``summary``)."""
    return _build(
        source,
        as_text=False,
        pdf_engine=pdf_engine,
        model=model,
        ocr=ocr,
        ocr_lang=ocr_lang,
        ocr_engine=ocr_engine,
        output=None,
        write=False,
        split=False,
    )
