"""AGENTS.md / CLAUDE.md instruction block tests."""

from __future__ import annotations

from pathlib import Path

from doc2ctx.init import BEGIN, BLOCK, END, update_instruction_file, update_instructions


def test_creates_instruction_file(tmp_path: Path) -> None:
    path = tmp_path / "AGENTS.md"

    action = update_instruction_file(path)
    text = path.read_text(encoding="utf-8")

    assert action == "created"
    assert text.startswith(BEGIN)
    assert "Read INDEX.md first" in text
    assert text.rstrip().endswith(END)


def test_appends_to_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "AGENTS.md"
    path.write_text("# Existing\n\nKeep this rule.\n", encoding="utf-8")

    action = update_instruction_file(path)
    text = path.read_text(encoding="utf-8")

    assert action == "updated"
    assert text.startswith("# Existing\n\nKeep this rule.")
    assert text.count(BEGIN) == 1
    assert text.count(END) == 1


def test_rerun_replaces_block_without_duplicating(tmp_path: Path) -> None:
    path = tmp_path / "AGENTS.md"
    update_instruction_file(path)
    update_instruction_file(path)

    text = path.read_text(encoding="utf-8")

    assert text.count(BEGIN) == 1
    assert text.count(END) == 1
    assert text.count("Read INDEX.md first") == 1


def test_replaces_stale_block(tmp_path: Path) -> None:
    path = tmp_path / "CLAUDE.md"
    path.write_text(
        f"# Notes\n\n{BEGIN}\nold instructions\n{END}\n\nAfter\n",
        encoding="utf-8",
    )

    update_instruction_file(path)
    text = path.read_text(encoding="utf-8")

    assert "old instructions" not in text
    assert BLOCK in text
    assert "# Notes" in text
    assert "After" in text


def test_updates_both_targets(tmp_path: Path) -> None:
    results = update_instructions(tmp_path)

    assert results == {"AGENTS.md": "created", "CLAUDE.md": "created"}
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").exists()
