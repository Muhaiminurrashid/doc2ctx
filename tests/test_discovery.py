"""Document discovery tests."""

from __future__ import annotations

import os
from pathlib import Path

from doc2ctx.discovery import iter_documents


def _write(path: Path, data: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_finds_supported_files_recursively(tmp_path: Path) -> None:
    _write(tmp_path / "a.pdf")
    _write(tmp_path / "notes" / "b.PPTX")
    _write(tmp_path / "notes" / "deep" / "c.docx")
    _write(tmp_path / "legacy.doc")
    _write(tmp_path / "ignore.txt")

    found = iter_documents(tmp_path)
    assert [path.relative_to(tmp_path).as_posix() for path in found] == [
        "a.pdf",
        "legacy.doc",
        "notes/b.PPTX",
        "notes/deep/c.docx",
    ]


def test_skips_hidden_and_build_directories(tmp_path: Path) -> None:
    _write(tmp_path / "keep.pdf")
    _write(tmp_path / ".hidden" / "skip.pdf")
    _write(tmp_path / ".doc2ctx" / "skip.pdf")
    _write(tmp_path / ".git" / "skip.pdf")
    _write(tmp_path / ".venv" / "skip.pdf")
    _write(tmp_path / "node_modules" / "skip.pdf")
    _write(tmp_path / "__pycache__" / "skip.pdf")
    _write(tmp_path / "build" / "skip.pdf")
    _write(tmp_path / "dist" / "skip.pdf")
    _write(tmp_path / ".hidden.pdf")

    assert iter_documents(tmp_path) == [tmp_path / "keep.pdf"]


def test_skips_symlinks_and_unsupported_files(tmp_path: Path) -> None:
    target = tmp_path / "target.pdf"
    _write(target)
    link = tmp_path / "link.pdf"
    try:
        os.symlink(target, link)
    except OSError:
        pass
    _write(tmp_path / "image.png")

    assert iter_documents(tmp_path) == [target]
