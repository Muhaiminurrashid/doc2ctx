"""Turn extracted pages into one Markdown document with page/slide markers."""

from __future__ import annotations

from .cleaning import clean_markdown
from .model import Extraction


def render_markdown(extraction: Extraction) -> str:
    parts: list[str] = []
    for page in extraction.pages:
        body = page.markdown.strip()
        if not body:
            continue
        parts.append(f"<!-- {extraction.label} {page.number} -->\n\n{body}")
    return clean_markdown("\n\n".join(parts))
