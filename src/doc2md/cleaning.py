"""Markdown cleanup.

Step 1 keeps this intentionally small: normalise whitespace and blank lines.
Full cleaning (repeated headers/footers, page numbers, junk slides, line
merging, near-duplicates) lands in step 2.
"""

from __future__ import annotations

import re

BLANK_RUN = re.compile(r"\n{3,}")
TRAILING_SPACE = re.compile(r"[ \t]+$", re.MULTILINE)


def clean_markdown(markdown: str) -> str:
    text = markdown.replace("\r\n", "\n").replace("\r", "\n")
    text = TRAILING_SPACE.sub("", text)
    text = BLANK_RUN.sub("\n\n", text)
    text = text.strip()
    return text + "\n" if text else ""


def to_plain_text(markdown: str) -> str:
    """Strip the Markdown syntax that matters for reading, keep the words."""
    text = re.sub(r"<!--.*?-->\n?", "", markdown, flags=re.DOTALL)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*[-*]\s+", "- ", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\|.*\|\s*$", lambda m: m.group(0).replace("|", ""), text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"
