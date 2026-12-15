"""Heading split and combined-output tests."""

from __future__ import annotations

from doc2ctx.split import (
    combine_markdown,
    count_pages,
    iter_headings,
    part_filename,
    slugify,
    split_sections,
)


def test_no_headings_means_no_split() -> None:
    assert split_sections("plain text only\n\nmore text") == []


def test_single_heading_means_no_split() -> None:
    assert split_sections("# Only Title\n\nbody") == []


def test_splits_on_repeated_highest_heading_level() -> None:
    markdown = "# Course\n\nintro\n\n## Alpha\n\nalpha body\n\n## Beta\n\nbeta body"

    sections = split_sections(markdown)

    assert [section.title for section in sections] == ["Alpha", "Beta"]
    assert sections[0].markdown.startswith("# Course")
    assert "intro" in sections[0].markdown
    assert "alpha body" in sections[0].markdown
    assert sections[1].markdown.endswith("beta body\n")


def test_falls_back_to_second_level_when_h1_appears_once() -> None:
    markdown = "# Course\n\n## Alpha\n\nalpha\n\n## Beta\n\nbeta"

    sections = split_sections(markdown)

    assert [section.title for section in sections] == ["Alpha", "Beta"]


def test_page_marker_moves_to_following_section() -> None:
    markdown = (
        "# Course\n\nintro\n\n"
        "## Alpha\n\nalpha body\n\n"
        "<!-- page 2 -->\n\n"
        "## Beta\n\nbeta body"
    )

    sections = split_sections(markdown)

    assert "<!-- page 2 -->" not in sections[0].markdown
    assert sections[1].markdown.startswith("<!-- page 2 -->\n\n## Beta")


def test_headings_inside_code_fences_do_not_split() -> None:
    markdown = (
        "# Course\n\n"
        "## Alpha\n\n"
        "```markdown\n## Not a section\n```\n\n"
        "## Beta\n\nbeta body"
    )

    sections = split_sections(markdown)

    assert [section.title for section in sections] == ["Alpha", "Beta"]


def test_iter_headings_skips_fenced_code() -> None:
    markdown = "# A\n```\n# no\n```\n## B\n~~~\n## no\n~~~\n### C"

    assert [(level, text) for _, level, text in iter_headings(markdown)] == [
        (1, "A"),
        (2, "B"),
        (3, "C"),
    ]


def test_slugify_and_part_filename() -> None:
    assert slugify("What Is AI?") == "what-is-ai"
    assert slugify("  ") == "section"
    assert slugify("x" * 100, max_length=10) == "xxxxxxxxxx"
    assert part_filename("topic1", 2, "What Is AI?", ".md") == (
        "topic1-02-what-is-ai.md"
    )


def test_count_pages_uses_markers_with_fallback() -> None:
    assert count_pages("<!-- page 1 -->\n\none\n\n<!-- page 2 -->\n\ntwo") == 2
    assert count_pages("no marker") == 1
    assert count_pages("   ") == 0


def test_combine_markdown_has_source_separators() -> None:
    combined = combine_markdown([("a.docx", "# A\n\ntext"), ("b.pdf", "# B\n\ntext")])

    assert combined.startswith("# Combined Course")
    assert "<!-- source: a.docx -->" in combined
    assert "<!-- source: b.pdf -->" in combined
    assert combined.index("a.docx") < combined.index("b.pdf")
    assert "\n---\n" in combined


def test_combine_plain_text_has_no_markdown_markers() -> None:
    combined = combine_markdown([("a.docx", "Body")], plain=True)

    assert combined.startswith("Combined Course")
    assert "Source: a.docx" in combined
    assert "<!--" not in combined
    assert "#" not in combined
