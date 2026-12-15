"""Installed package metadata tests."""

from __future__ import annotations

import importlib.metadata

import doc2ctx


def test_version_matches_installed_metadata() -> None:
    assert doc2ctx.__version__ == importlib.metadata.version("doc2ctx")


def test_console_script_entry_point() -> None:
    scripts = importlib.metadata.entry_points(group="console_scripts")
    doc2ctx_script = next(item for item in scripts if item.name == "doc2ctx")

    assert doc2ctx_script.value == "doc2ctx.cli:app"
