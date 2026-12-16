"""Cache serialization, hits and ownership tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from doc2ctx.cache import (
    CACHE_DIR,
    Cache,
    CacheEntry,
    CachePart,
    cache_config,
    cache_dir,
    cache_path,
    delete_owned_output,
    hash_file,
    load_cache,
    load_matching_cache,
    save_cache,
)


def _entry(
    *,
    digest: str = "abc",
    output: str = ".doc2ctx/a.md",
    split: bool = False,
    parts: list[CachePart] | None = None,
) -> CacheEntry:
    return CacheEntry(
        hash=digest,
        size=3,
        mtime=1.0,
        output=output,
        pages=1,
        label="page",
        headings=["Title"],
        raw_tokens=10,
        clean_tokens=5,
        split=split,
        parts=parts or [],
    )


def test_cache_dir_uses_rebranded_name() -> None:
    assert CACHE_DIR == ".doc2ctx"


def test_hash_file_changes_with_content(tmp_path: Path) -> None:
    path = tmp_path / "a.bin"
    path.write_bytes(b"one")
    first = hash_file(path)
    path.write_bytes(b"two")

    assert first != hash_file(path)


def test_cache_config_includes_split() -> None:
    assert cache_config("gpt-4o", "auto")["split"] is False
    assert cache_config("gpt-4o", "auto", split=True)["split"] is True


def test_cache_config_includes_ocr_settings() -> None:
    default = cache_config("gpt-4o", "auto")
    assert default["ocr"] is False
    assert default["ocr_lang"] == "eng"
    assert default["ocr_engine"] == "auto"

    configured = cache_config("gpt-4o", "auto", ocr=True, ocr_lang="eng+ben")
    assert configured["ocr"] is True
    assert configured["ocr_lang"] == "eng+ben"
    assert configured["ocr_engine"] in {"tesseract", "rapidocr"}

    assert cache_config("gpt-4o", "auto", ocr_lang=" ben ")["ocr_lang"] == "eng"
    assert (
        cache_config("gpt-4o", "auto", ocr=True, ocr_lang=" ben ")["ocr_lang"] == "ben"
    )
    assert (cache_config("gpt-4o", "auto", ocr=True, ocr_engine=" RAPIDOCR "))[
        "ocr_engine"
    ] == "rapidocr"
    assert cache_config("gpt-4o", "auto", ocr_engine="rapidocr")["ocr_engine"] == "auto"


def test_cache_config_resolves_auto_ocr_engine(monkeypatch) -> None:
    monkeypatch.setattr("doc2ctx.cache.shutil.which", lambda name: "/usr/bin/tesseract")
    assert cache_config("gpt-4o", "auto", ocr=True)["ocr_engine"] == "tesseract"

    monkeypatch.setattr("doc2ctx.cache.shutil.which", lambda name: None)
    assert cache_config("gpt-4o", "auto", ocr=True)["ocr_engine"] == "rapidocr"


def test_save_and_load_round_trip_with_parts(tmp_path: Path) -> None:
    config = cache_config("gpt-4o", "auto", split=True)
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry(
        split=True,
        parts=[
            CachePart(
                output=".doc2ctx/a-01-alpha.md",
                title="Alpha",
                tokens=7,
                pages=2,
            )
        ],
    )
    save_cache(cache)

    loaded = load_cache(tmp_path, config)

    assert loaded.config_matches
    entry = loaded.entries["a.docx"]
    assert entry.split is True
    assert entry.parts[0].title == "Alpha"
    assert entry.parts[0].pages == 2
    assert not list(cache_dir(tmp_path).glob("*.tmp"))


@pytest.mark.parametrize(
    "payload",
    ["{not json", "[]", "null", "42", '"text"', '{"entries": "x"}', '{"entries": []}'],
)
def test_corrupt_cache_starts_fresh_with_warning(tmp_path: Path, payload: str) -> None:
    directory = cache_dir(tmp_path)
    directory.mkdir()
    cache_path(tmp_path).write_text(payload, encoding="utf-8")

    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))

    assert cache.entries == {}
    assert any("cache unreadable" in item for item in cache.warnings)


def test_malformed_entry_fields_do_not_drop_entry(tmp_path: Path) -> None:
    directory = cache_dir(tmp_path)
    directory.mkdir()
    cache_path(tmp_path).write_text(
        """
        {
          "entries": {
            "a.docx": {
              "hash": "h",
              "output": ".doc2ctx/a.md",
              "headings": null,
              "warnings": "oops",
              "parts": [null, {"output": ".doc2ctx/a-01.md"}]
            }
          }
        }
        """,
        encoding="utf-8",
    )

    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))

    entry = cache.entries["a.docx"]
    assert entry.headings == []
    assert entry.warnings == []
    assert [part.output for part in entry.parts] == [".doc2ctx/a-01.md"]


def test_cache_ignores_non_object_metadata(tmp_path: Path) -> None:
    directory = cache_dir(tmp_path)
    directory.mkdir()
    cache_path(tmp_path).write_text(
        '{"entries": {}, "config": [], "last_run": []}', encoding="utf-8"
    )

    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))

    assert cache.stored_config == {}
    assert cache.last_run == {}


def test_config_mismatch_disables_hits(tmp_path: Path) -> None:
    cache = Cache(
        root=tmp_path,
        config=cache_config("gpt-4o", "auto", split=True),
        entries={"a.docx": _entry()},
        config_matches=False,
    )

    assert cache.get("a.docx", "abc", ".doc2ctx/a.md") is None


def test_changed_hash_disables_hit(tmp_path: Path) -> None:
    output = tmp_path / ".doc2ctx" / "a.md"
    output.parent.mkdir()
    output.write_text("x", encoding="utf-8")
    cache = Cache(
        root=tmp_path,
        config=cache_config("gpt-4o", "auto"),
        entries={"a.docx": _entry()},
    )

    assert cache.get("a.docx", "different", ".doc2ctx/a.md") is None
    assert cache.get("a.docx", "abc", ".doc2ctx/a.md") is not None


def test_unsplit_hit_requires_expected_output(tmp_path: Path) -> None:
    output = tmp_path / ".doc2ctx" / "a.md"
    output.parent.mkdir()
    output.write_text("x", encoding="utf-8")
    cache = Cache(
        root=tmp_path,
        config=cache_config("gpt-4o", "auto"),
        entries={"a.docx": _entry()},
    )

    assert cache.get("a.docx", "abc", ".doc2ctx/other.md") is None


def test_split_hit_requires_all_parts(tmp_path: Path) -> None:
    part = tmp_path / ".doc2ctx" / "a-01-alpha.md"
    cache = Cache(
        root=tmp_path,
        config=cache_config("gpt-4o", "auto", split=True),
        entries={
            "a.docx": _entry(
                split=True,
                parts=[CachePart(output=".doc2ctx/a-01-alpha.md", title="Alpha")],
            )
        },
    )

    assert cache.get("a.docx", "abc", ".doc2ctx/a.md") is None

    part.parent.mkdir()
    part.write_text("x", encoding="utf-8")
    assert cache.get("a.docx", "abc", ".doc2ctx/a.md") is not None


def test_load_matching_cache_finds_split_config(tmp_path: Path) -> None:
    config = cache_config("gpt-4o", "auto", split=True)
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry(
        split=True,
        parts=[CachePart(output=".doc2ctx/a-01.md", title="A")],
    )
    save_cache(cache)

    loaded = load_matching_cache(tmp_path, "gpt-4o", "auto")

    assert loaded.config_matches
    assert loaded.config["split"] is True
    assert "a.docx" in loaded.entries


def test_load_matching_cache_preserves_split_when_model_differs(
    tmp_path: Path,
) -> None:
    config = cache_config("gpt-4o", "auto", split=True)
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry(
        split=True,
        parts=[CachePart(output=".doc2ctx/a-01.md", title="A")],
    )
    save_cache(cache)

    loaded = load_matching_cache(tmp_path, "other-model", "auto")

    assert not loaded.config_matches
    assert loaded.stored_config["split"] is True
    assert loaded.config["split"] is True
    assert "a.docx" in loaded.entries


def test_load_matching_cache_preserves_split_when_pdf_engine_differs(
    tmp_path: Path,
) -> None:
    config = cache_config("gpt-4o", "auto", split=True)
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry(
        split=True,
        parts=[CachePart(output=".doc2ctx/a-01.md", title="A")],
    )
    save_cache(cache)

    loaded = load_matching_cache(tmp_path, "gpt-4o", "markitdown")

    assert not loaded.config_matches
    assert loaded.config["split"] is True
    assert "a.docx" in loaded.entries


def test_load_matching_cache_preserves_unsplit_when_model_differs(
    tmp_path: Path,
) -> None:
    config = cache_config("gpt-4o", "auto")
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry()
    save_cache(cache)

    loaded = load_matching_cache(tmp_path, "other-model", "auto")

    assert not loaded.config_matches
    assert loaded.stored_config["split"] is False
    assert loaded.config["split"] is False
    assert "a.docx" in loaded.entries


def test_delete_owned_output_only_inside_cache_dir(tmp_path: Path) -> None:
    inside = tmp_path / ".doc2ctx" / "a.md"
    inside.parent.mkdir()
    inside.write_text("x", encoding="utf-8")
    outside = tmp_path / "a.md"
    outside.write_text("x", encoding="utf-8")

    delete_owned_output(tmp_path, ".doc2ctx/a.md")
    delete_owned_output(tmp_path, "../a.md")

    assert not inside.exists()
    assert outside.exists()


def test_load_matching_cache_preserves_split_when_ocr_differs(
    tmp_path: Path,
) -> None:
    config = cache_config("gpt-4o", "auto", split=True)
    cache = Cache(root=tmp_path, config=config)
    cache.entries["a.docx"] = _entry(
        split=True,
        parts=[CachePart(output=".doc2ctx/a-01.md", title="A")],
    )
    save_cache(cache)

    loaded = load_matching_cache(tmp_path, "gpt-4o", "auto", ocr=True, ocr_lang="eng")

    assert not loaded.config_matches
    assert loaded.config["split"] is True
    assert loaded.config["ocr"] is True
    assert loaded.config["ocr_lang"] == "eng"
    assert "a.docx" in loaded.entries
