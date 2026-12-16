"""INDEX.md generation tests."""

from __future__ import annotations

from pathlib import Path

from doc2ctx.cache import Cache, CacheEntry, CachePart, cache_config
from doc2ctx.index import _link, rebuild_index, top_headings
from doc2ctx.markdown import escape_table_cell


def _entry(
    *,
    output: str = ".doc2ctx/a.md",
    pages: int = 1,
    headings: list[str] | None = None,
    clean_tokens: int = 12,
    split: bool = False,
    parts: list[CachePart] | None = None,
) -> CacheEntry:
    return CacheEntry(
        hash="h",
        size=1,
        mtime=0.0,
        output=output,
        pages=pages,
        label="page",
        headings=["Intro"] if headings is None else headings,
        clean_tokens=clean_tokens,
        split=split,
        parts=parts or [],
    )


def _cache(root: Path, entries: dict[str, CacheEntry]) -> Cache:
    return Cache(root=root, config=cache_config("gpt-4o", "auto"), entries=entries)


def test_top_headings_ignores_fenced_code() -> None:
    markdown = "# Real\n\n```md\n# Fake\n```\n\n~~~\n## Fake\n~~~\n\n## Sub"

    assert top_headings(markdown) == ["Real"]


def test_top_headings_ignores_fenced_heading_before_real_h2() -> None:
    assert top_headings("```\n## Fake\n```\n## Real") == ["Real"]


def test_top_headings_picks_highest_level_present() -> None:
    assert top_headings("## A\n\n### B\n\n## C") == ["A", "C"]


def test_top_headings_strips_emphasis_and_normalizes_space() -> None:
    assert top_headings("# **Big**   Title") == ["Big Title"]


def test_top_headings_empty_when_only_fenced_headings() -> None:
    assert top_headings("```\n# Fake\n```") == []


def test_cell_escapes_backslash_before_pipe_and_normalizes_newlines() -> None:
    assert escape_table_cell("a|b") == r"a\|b"
    assert escape_table_cell(r"a\|b") == r"a\\\|b"
    assert escape_table_cell("a\r\nb") == "a b"
    assert escape_table_cell("a\rb") == "a b"


def test_link_strips_cache_prefix() -> None:
    assert _link(".doc2ctx/sub/a b.md") == "[sub/a b.md](<sub/a b.md>)"


def test_rebuild_index_creates_empty_index(tmp_path: Path) -> None:
    path = rebuild_index(tmp_path, _cache(tmp_path, {}))

    text = path.read_text(encoding="utf-8")

    assert path == tmp_path / ".doc2ctx" / "INDEX.md"
    assert "- Documents: 0" in text
    assert "| Source | Converted | Pages | Tokens | Top headings |" in text
    assert "Combined:" not in text


def test_rebuild_index_writes_unsplit_row(tmp_path: Path) -> None:
    cache = _cache(
        tmp_path,
        {
            "sub/a.docx": _entry(
                output=".doc2ctx/sub/a.md",
                pages=2,
                headings=["Intro | Overview", "Second"],
                clean_tokens=1234,
            )
        },
    )

    text = rebuild_index(tmp_path, cache).read_text(encoding="utf-8")

    assert (
        "| `sub/a.docx` | [sub/a.md](<sub/a.md>) | 2 | ~1,234 | "
        "Intro \\| Overview; Second |"
    ) in text


def test_rebuild_index_escapes_pipe_in_link_cell(tmp_path: Path) -> None:
    cache = _cache(tmp_path, {"a.docx": _entry(output=".doc2ctx/a|b.md")})

    text = rebuild_index(tmp_path, cache).read_text(encoding="utf-8")

    assert r"[a\|b.md](<a\|b.md>)" in text


def test_rebuild_index_writes_split_rows(tmp_path: Path) -> None:
    cache = _cache(
        tmp_path,
        {
            "a.docx": _entry(
                output=".doc2ctx/a-01-alpha.md",
                split=True,
                parts=[
                    CachePart(
                        output=".doc2ctx/a-01-alpha.md",
                        title="Alpha",
                        tokens=1234,
                        pages=2,
                    ),
                    CachePart(
                        output=".doc2ctx/a-02-beta.md",
                        title="Beta",
                        tokens=99,
                    ),
                ],
            )
        },
    )

    text = rebuild_index(tmp_path, cache).read_text(encoding="utf-8")

    assert (
        "| `a.docx` (1/2) | [a-01-alpha.md](<a-01-alpha.md>) | 2 | ~1,234 | Alpha |"
    ) in text
    assert (
        "| `a.docx` (2/2) | [a-02-beta.md](<a-02-beta.md>) | — | ~99 | Beta |"
    ) in text


def test_rebuild_index_links_combined_course(tmp_path: Path) -> None:
    course = tmp_path / ".doc2ctx" / "course.md"
    course.parent.mkdir()
    course.write_text("x", encoding="utf-8")
    cache = _cache(tmp_path, {"a.docx": _entry()})

    text = rebuild_index(tmp_path, cache).read_text(encoding="utf-8")

    assert "- Combined: [course.md](<course.md>)" in text
