"""Markdown cleanup.

Steps applied per document:

1. normalise bullet glyphs and bold headings;
2. drop repeated headers/footers;
3. drop page/slide numbers;
4. drop empty pages and "Thank you"/"Questions?" pages;
5. merge lines broken mid-sentence;
6. close gaps inside lists;
7. drop near-duplicate paragraphs and pages;
8. collapse blank lines.

Tables, headings, speaker notes and page markers are preserved.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .model import Page

GLYPHS = "❑❖▪◦•◆●■□▫‣⁃"

HEADING_BOLD = re.compile(r"^(#{1,6}\s+)(?:\*\*|__)(.+?)(?:\*\*|__)\s*$")
HEADING_GLYPHS = re.compile(rf"^(#{{1,6}}\s+)(?:[{GLYPHS}]+\s*)+")
LEADING_GLYPHS = re.compile(rf"^(\s*)(?:[{GLYPHS}]+\s*)+")
GLYPH_AFTER_BULLET = re.compile(rf"^(\s*-\s*)(?:[{GLYPHS}]+\s*)+")
INLINE_GLYPHS = re.compile(rf"\s+[{GLYPHS}]+\s*")
PAGE_NUMBER = re.compile(
    r"^\s*(?:\*\*|\*|__|_)?\s*(?:(?:page|p\.?|slide)\s*)?"
    r"(\d{1,4})\s*(?:(?:/|of)\s*\d{1,4})?\s*(?:\*\*|\*|__|_)?\s*$",
    re.IGNORECASE,
)
BLANK_RUN = re.compile(r"\n{3,}")
TRAILING_SPACE = re.compile(r"[ \t]+$", re.MULTILINE)
NON_WORD = re.compile(r"[^a-z0-9 ]+")

SPECIAL_PREFIXES = ("#", "|", "<!--", "![", ">", "```")
JUNK_WORDS = {
    "thank",
    "thanks",
    "you",
    "question",
    "questions",
    "any",
    "q",
    "a",
    "the",
    "end",
    "see",
    "later",
    "bye",
    "goodbye",
    "discussion",
    "discuss",
}


@dataclass
class CleaningStats:
    removed_pages: int = 0
    removed_lines: int = 0


def _is_special(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(SPECIAL_PREFIXES)


def _has_glyph(line: str) -> bool:
    return any(ch in line for ch in GLYPHS)


def _glyph_to_bullets(line: str) -> list[str]:
    """Split a line containing several bullet glyphs into separate items."""
    stripped = line.lstrip()
    if _has_glyph(line) and (
        stripped[:1] in GLYPHS or stripped.startswith(("- ", "* "))
    ):
        indent = re.match(r"^(\s*)", line).group(1)
        body = stripped
        if body.startswith(("- ", "* ")):
            body = body[2:]
        body = LEADING_GLYPHS.sub("", body)
        parts = [part.strip() for part in INLINE_GLYPHS.split(body)]
        parts = [part for part in parts if part]
        if len(parts) > 1:
            return [f"{indent}- {part}" for part in parts]
    return [line]


def _normalise_line(line: str) -> str:
    match = HEADING_BOLD.match(line)
    if match:
        line = f"{match.group(1)}{match.group(2).strip()}"

    line = HEADING_GLYPHS.sub(r"\1", line)
    line = LEADING_GLYPHS.sub(r"\1- ", line)
    line = GLYPH_AFTER_BULLET.sub(r"\1", line)
    return line.rstrip()


def _normalise_lines(text: str) -> list[str]:
    result: list[str] = []
    for raw in text.split("\n"):
        for line in _glyph_to_bullets(raw):
            result.append(_normalise_line(line))
    return result


def _comparable(line: str) -> str | None:
    """Key used to spot repeated headers; None means 'never remove'."""
    stripped = line.strip()
    if not stripped or len(stripped) > 120 or _is_special(stripped):
        return None
    if PAGE_NUMBER.match(stripped):
        return None
    key = re.sub(r"\s+", " ", stripped.lower())
    return key if len(key) >= 3 else None


def _edge_indices(lines: list[str], head: int = 2, tail: int = 1) -> set[int]:
    """Indices of the first and last non-empty lines: header/footer zone."""
    non_empty = [index for index, line in enumerate(lines) if line.strip()]
    return set(non_empty[:head] + non_empty[-tail:])


def _drop_repeated_lines(pages: list[tuple[int, list[str]]], stats: CleaningStats):
    counts: Counter[str] = Counter()
    edges: dict[int, set[int]] = {}
    for position, (_, lines) in enumerate(pages):
        edge = _edge_indices(lines)
        edges[position] = edge
        keys = {_comparable(lines[index]) for index in edge}
        for key in keys:
            if key:
                counts[key] += 1

    threshold = max(2, (len(pages) + 1) // 2)
    repeated = {key for key, count in counts.items() if count >= threshold}
    if not repeated:
        return pages

    cleaned = []
    for position, (number, lines) in enumerate(pages):
        kept = []
        for index, line in enumerate(lines):
            key = _comparable(line)
            if index in edges[position] and key and key in repeated:
                stats.removed_lines += 1
                continue
            kept.append(line)
        cleaned.append((number, kept))
    return cleaned


def _drop_page_numbers(
    pages: list[tuple[int, list[str]]], stats: CleaningStats
) -> list[tuple[int, list[str]]]:
    if len(pages) < 2:
        return pages

    cleaned = []
    for number, lines in pages:
        kept = []
        for line in lines:
            match = PAGE_NUMBER.match(line.strip())
            if match and int(match.group(1)) == number:
                stats.removed_lines += 1
                continue
            kept.append(line)
        cleaned.append((number, kept))
    return cleaned


def _is_junk_page(text: str) -> bool:
    words = NON_WORD.sub(" ", text.lower()).split()
    if not words:
        return True
    return all(word in JUNK_WORDS for word in words)


def _mergeable(previous: str, current: str) -> bool:
    prev = previous.rstrip()
    cur = current.lstrip()
    if not prev or not cur:
        return False
    if _is_special(prev) or _is_special(cur):
        return False
    if prev.startswith(("- ", "* ")) or cur.startswith(("- ", "* ")):
        return False
    if prev[-1] in ".!?:;":
        return False
    first = cur[0]
    return first.islower() or first in "([\"'"


def _merge_lines(text: str) -> str:
    output: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            output.append("")
            continue
        if output and output[-1].strip() and _mergeable(output[-1], line):
            output[-1] = output[-1].rstrip() + " " + line.lstrip()
        elif (
            len(output) >= 2
            and not output[-1].strip()
            and output[-2].strip()
            and _mergeable(output[-2], line)
        ):
            output.pop()
            output[-1] = output[-1].rstrip() + " " + line.lstrip()
        else:
            output.append(line.rstrip())
    return "\n".join(output)


def _is_list_item(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(("- ", "* ")) or bool(re.match(r"^\d+\.\s", stripped))


def _collapse_list_gaps(text: str) -> str:
    lines = text.split("\n")
    output: list[str] = []
    for index, line in enumerate(lines):
        if not line.strip():
            previous = output[-1] if output else ""
            following = ""
            for lookahead in lines[index + 1 :]:
                if lookahead.strip():
                    following = lookahead
                    break
            if _is_list_item(previous) and _is_list_item(following):
                continue
        output.append(line)
    return "\n".join(output)


def _tidy(text: str) -> str:
    text = TRAILING_SPACE.sub("", text)
    text = BLANK_RUN.sub("\n\n", text)
    return text.strip()


def _duplicate_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _drop_duplicate_blocks(pages: list[Page], stats: CleaningStats) -> list[Page]:
    seen: set[str] = set()
    for page in pages:
        blocks = re.split(r"\n\s*\n", page.markdown)
        kept: list[str] = []
        for block in blocks:
            stripped = block.strip()
            key = _duplicate_key(stripped)
            if len(key) >= 40 and not _is_special(stripped) and key in seen:
                stats.removed_lines += 1
                continue
            if len(key) >= 40 and not _is_special(stripped):
                seen.add(key)
            kept.append(block)
        page.markdown = "\n\n".join(kept)
    return pages


def _drop_duplicate_pages(pages: list[Page], stats: CleaningStats) -> list[Page]:
    output: list[Page] = []
    previous_key = ""
    for page in pages:
        key = _duplicate_key(page.markdown)
        if len(key) >= 80 and key == previous_key:
            stats.removed_pages += 1
            continue
        output.append(page)
        previous_key = key
    return output


def clean_pages(
    pages: list[Page], label: str = "page"
) -> tuple[list[Page], CleaningStats]:
    """Clean pages and report what was removed."""
    stats = CleaningStats()

    working = [(page.number, _normalise_lines(page.markdown)) for page in pages]
    if len(working) > 1:
        working = _drop_repeated_lines(working, stats)
        working = _drop_page_numbers(working, stats)

    kept_pages: list[Page] = []
    for number, lines in working:
        text = "\n".join(lines).strip()
        if not text:
            stats.removed_pages += 1
            continue
        if "![" not in text and _is_junk_page(text):
            stats.removed_pages += 1
            continue
        cleaned = _collapse_list_gaps(_merge_lines(text))
        kept_pages.append(Page(number, _tidy(cleaned)))

    kept_pages = _drop_duplicate_blocks(kept_pages, stats)
    kept_pages = _drop_duplicate_pages(kept_pages, stats)
    return kept_pages, stats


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
    text = re.sub(
        r"^\s*\|.*\|\s*$",
        lambda match: re.sub(
            r"\\(.)|(\|)",
            lambda inner: inner.group(1) if inner.group(1) is not None else "",
            match.group(0),
        ),
        text,
        flags=re.MULTILINE,
    )
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"
