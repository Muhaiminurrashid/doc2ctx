"""Split a rendered document by its top-level headings."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
EMPHASIS = re.compile(r"(?:\*\*|__|\*|_)")
NON_SLUG = re.compile(r"[^a-z0-9]+")
MARKER = re.compile(r"<!--\s*(?:page|slide)\s+\d+\s*-->")


@dataclass
class Section:
    title: str
    markdown: str


def slugify(text: str, max_length: int = 40) -> str:
    slug = NON_SLUG.sub("-", text.lower()).strip("-")
    return slug[:max_length].strip("-") or "section"


def iter_headings(markdown: str) -> Iterator[tuple[int, int, str]]:
    """Yield ``(line index, level, raw title)`` for headings outside fences."""
    fence: str | None = None
    for index, line in enumerate(markdown.splitlines()):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if fence is None:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence is not None:
            continue
        match = HEADING.match(line)
        if match:
            yield index, len(match.group(1)), match.group(2)


def split_sections(markdown: str) -> list[Section]:
    """Split on the highest heading level present.

    Returns an empty list when the document has no headings or only one
    section at that level, so callers can fall back to a single file.
    """
    lines = markdown.splitlines()
    headings = [
        (index, level, EMPHASIS.sub("", title).strip())
        for index, level, title in iter_headings(markdown)
    ]

    if not headings:
        return []

    counts = Counter(level for _, level, _ in headings)
    candidates = [level for level, count in counts.items() if count >= 2]
    if not candidates:
        return []
    top = min(candidates)
    starts = [(index, title) for index, level, title in headings if level == top]
    if len(starts) < 2:
        return []

    def leading_start(index: int) -> int:
        """Move page markers and blank lines onto the section they precede."""
        cursor = index - 1
        while cursor >= 0 and (
            not lines[cursor].strip() or MARKER.fullmatch(lines[cursor].strip())
        ):
            cursor -= 1
        return cursor + 1

    boundaries = [0] + [leading_start(index) for index, _ in starts[1:]]
    sections: list[Section] = []
    for position, (_, title) in enumerate(starts):
        start = boundaries[position]
        end = boundaries[position + 1] if position + 1 < len(boundaries) else len(lines)
        body = lines[start:end]
        sections.append(Section(title, "\n".join(body).strip() + "\n"))
    return sections


def count_pages(markdown: str) -> int:
    markers = len(MARKER.findall(markdown))
    if markers:
        return markers
    return 1 if markdown.strip() else 0


def part_filename(base_stem: str, index: int, title: str, suffix: str) -> str:
    return f"{base_stem}-{index:02d}-{slugify(title)}{suffix}"


def combine_markdown(chunks: list[tuple[str, str]], plain: bool = False) -> str:
    """Join converted documents with clear, agent-readable separators."""
    if plain:
        lines = ["Combined Course", ""]
        for rel, text in chunks:
            lines.extend([f"Source: {rel}", "", text.strip(), "", "=" * 60, ""])
        return "\n".join(lines).rstrip() + "\n"

    lines = ["# Combined Course", ""]
    for rel, text in chunks:
        lines.extend([f"<!-- source: {rel} -->", "", text.strip(), "", "---", ""])
    return "\n".join(lines).rstrip() + "\n"
