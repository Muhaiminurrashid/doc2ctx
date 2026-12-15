"""Shared data types passed between extractors, cleaning and rendering."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Page:
    """One logical page or slide, already rendered to Markdown."""

    number: int
    markdown: str


@dataclass
class Extraction:
    """Result of parsing a document.

    ``pages`` holds rendered Markdown, ``raw_text`` holds the untouched plain
    text used only for token accounting, and ``label`` is the marker word
    (``page`` for PDFs, ``slide`` for presentations).
    """

    pages: list[Page]
    raw_text: str
    label: str = "page"
    warnings: list[str] = field(default_factory=list)


class ConversionError(Exception):
    """Raised when a document cannot be converted (unsupported or broken)."""
