"""Markdown cleaning and plain-text conversion tests."""

from __future__ import annotations

from doc2ctx.cleaning import clean_markdown, clean_pages, to_plain_text
from doc2ctx.model import Page


def test_normalises_glyphs_bullets_and_bold_headings() -> None:
    pages = [
        Page(
            1,
            "# **Title**\n\n❑ One ❑ Two\n\n- ❑ Alpha\n\n❖ Beta",
        )
    ]

    cleaned, _ = clean_pages(pages)
    text = cleaned[0].markdown

    assert "# Title" in text
    assert "- One\n- Two" in text
    assert "- Alpha" in text
    assert "- Beta" in text
    assert "❑" not in text
    assert "**" not in text


def test_drops_repeated_headers_page_numbers_and_blank_pages() -> None:
    pages = [
        Page(1, "Course 411\n\nFirst body paragraph.\n\n1"),
        Page(2, "Course 411\n\nSecond body paragraph.\n\n2"),
        Page(3, "Course 411\n\nThird body paragraph.\n\n3"),
        Page(4, "   "),
    ]

    cleaned, stats = clean_pages(pages)
    text = "\n".join(page.markdown for page in cleaned)

    assert "Course 411" not in text
    assert "First body paragraph." in text
    assert "Second body paragraph." in text
    assert "Third body paragraph." in text
    assert "\n1" not in text
    assert stats.removed_pages == 1


def test_drops_junk_and_empty_pages() -> None:
    pages = [
        Page(1, "Thank you"),
        Page(2, "Questions?"),
        Page(3, "Real content stays here."),
        Page(4, ""),
    ]

    cleaned, stats = clean_pages(pages)

    assert [page.markdown for page in cleaned] == ["Real content stays here."]
    assert stats.removed_pages == 3


def test_merges_broken_lines_and_collapses_list_gaps() -> None:
    pages = [Page(1, "This sentence is\ncontinued on the next line.\n\n- One\n\n- Two")]

    cleaned, _ = clean_pages(pages)
    text = cleaned[0].markdown

    assert "This sentence is continued on the next line." in text
    assert "- One\n- Two" in text


def test_drops_duplicate_long_blocks() -> None:
    repeated = "This paragraph is long enough to be deduplicated across pages."
    pages = [
        Page(1, f"P1 one\nP1 two\nP1 three\n\n{repeated}\n\nP1 end"),
        Page(2, f"P2 one\nP2 two\nP2 three\n\n{repeated}\n\nP2 end"),
        Page(3, "A different closing paragraph."),
    ]

    cleaned, stats = clean_pages(pages)
    text = "\n".join(page.markdown for page in cleaned)

    assert text.count(repeated) == 1
    assert stats.removed_lines >= 1
    assert "A different closing paragraph." in text


def test_clean_markdown_normalises_whitespace() -> None:
    assert clean_markdown("a\r\n\r\n\r\nb   ") == "a\n\nb\n"
    assert clean_markdown("   ") == ""


def test_to_plain_text_unescapes_table_cells() -> None:
    markdown = "| A | B |\n| --- | --- |\n| a\\|b | C:\\\\tmp |\n"

    text = to_plain_text(markdown)

    assert "a|b" in text
    assert "C:\\tmp" in text
    assert "\\\\" not in text


def test_to_plain_text_removes_markup_but_keeps_words() -> None:
    markdown = (
        "<!-- page 1 -->\n\n"
        "# Title\n\n"
        "**Bold** and *italic*.\n\n"
        "![figure](image.png)\n\n"
        "[Link](https://example.com)\n\n"
        "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
        "- Item"
    )

    text = to_plain_text(markdown)

    assert text.startswith("Title")
    assert "Bold and italic." in text
    assert "Link" in text and "https://example.com" not in text
    assert "image.png" not in text
    assert "A  B" in text
    assert "- Item" in text
    for markup in ("<!--", "#", "**", "![", "|"):
        assert markup not in text
