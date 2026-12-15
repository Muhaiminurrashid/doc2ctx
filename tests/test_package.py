"""Installed package metadata tests."""

from __future__ import annotations

import importlib.metadata

import doc2md


def test_version_matches_installed_metadata() -> None:
    assert doc2md.__version__ == importlib.metadata.version("doc2md")


def test_console_script_entry_point() -> None:
    scripts = importlib.metadata.entry_points(group="console_scripts")
    doc2md_script = next(item for item in scripts if item.name == "doc2md")

    assert doc2md_script.value == "doc2md.cli:app"
