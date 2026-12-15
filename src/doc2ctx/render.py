"""Turn cleaned pages into one Markdown document with page/slide markers."""

from __future__ import annotations

from .cleaning import clean_markdown
from .model import Extraction, Page


def render_pages(pages: list[Page], label: str = "page") -> str:
    parts: list[str] = []
    for page in pages:
        body = page.markdown.strip()
        if not body:
            continue
        parts.append(f"<!-- {label} {page.number} -->\n\n{body}")
    return clean_markdown("\n\n".join(parts))


def render_markdown(extraction: Extraction) -> str:
    return render_pages(extraction.pages, extraction.label)
