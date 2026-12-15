"""Find convertible documents inside a folder."""

from __future__ import annotations

import os
from pathlib import Path

from .extractors import ALL_SUFFIXES

SKIP_DIRS = {
    ".doc2ctx",
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
}


def iter_documents(root: Path) -> list[Path]:
    """Return supported files under ``root`` in deterministic order.

    Hidden directories, environment/build directories and symlinks are skipped
    so a project folder can be scanned safely.
    """
    root = root.resolve()
    results: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in SKIP_DIRS and not name.startswith(".")
        )
        current = Path(dirpath)
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            path = current / name
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() in ALL_SUFFIXES:
                results.append(path)

    return results
