"""Folder conversion and project sync tests."""

from __future__ import annotations

from pathlib import Path

from doc2ctx.batch import (
    convert_folder,
    plan_outputs,
    plan_outputs_beside,
    sync_folder,
)
from doc2ctx.cache import cache_config, load_cache


def test_plan_outputs_beside_disambiguates_collisions(tmp_path: Path) -> None:
    files = [tmp_path / "a.pdf", tmp_path / "a.docx", tmp_path / "b.pdf"]

    mapping = plan_outputs_beside(files)

    assert mapping[tmp_path / "a.pdf"] == tmp_path / "a.pdf.md"
    assert mapping[tmp_path / "a.docx"] == tmp_path / "a.docx.md"
    assert mapping[tmp_path / "b.pdf"] == tmp_path / "b.md"


def test_plan_outputs_beside_uses_text_suffix(tmp_path: Path) -> None:
    files = [tmp_path / "a.pdf"]

    assert plan_outputs_beside(files, as_text=True)[files[0]] == tmp_path / "a.txt"


def test_plan_outputs_disambiguates_inside_cache(tmp_path: Path) -> None:
    files = [tmp_path / "a.pdf", tmp_path / "a.docx"]

    mapping = plan_outputs(tmp_path, files)

    assert mapping[tmp_path / "a.pdf"] == ".doc2ctx/a.pdf.md"
    assert mapping[tmp_path / "a.docx"] == ".doc2ctx/a.docx.md"


def test_plan_outputs_beside_avoids_reserved_and_duplicate_names(
    tmp_path: Path,
) -> None:
    files = [tmp_path / "course.docx", tmp_path / "course.docx.pdf"]

    mapping = plan_outputs_beside(files, reserved={tmp_path / "course.md"})

    assert len(set(mapping.values())) == len(files)
    assert tmp_path / "course.md" not in mapping.values()


def test_plan_outputs_beside_avoids_nested_path_conflicts(tmp_path: Path) -> None:
    files = [tmp_path / "a.docx", tmp_path / "a.md" / "x.docx"]

    outputs = list(plan_outputs_beside(files).values())

    assert tmp_path / "a.md" in outputs
    assert not any(
        str(output).startswith(f"{tmp_path / 'a.md'}/") for output in outputs
    )


def test_plan_outputs_avoids_nested_path_conflicts(tmp_path: Path) -> None:
    files = [tmp_path / "a.docx", tmp_path / "a.md" / "x.docx"]

    outputs = list(plan_outputs(tmp_path, files).values())

    assert ".doc2ctx/a.md" in outputs
    assert not any(output.startswith(".doc2ctx/a.md/") for output in outputs)


def test_plan_outputs_is_case_insensitive(tmp_path: Path) -> None:
    files = [tmp_path / "A.docx", tmp_path / "a.pdf"]

    outputs = list(plan_outputs(tmp_path, files).values())

    assert len({output.casefold() for output in outputs}) == len(outputs)


def test_plan_outputs_avoids_reserved_and_duplicate_names(tmp_path: Path) -> None:
    files = [
        tmp_path / "INDEX.docx",
        tmp_path / "course.docx",
        tmp_path / "a.pdf",
        tmp_path / "a.docx",
        tmp_path / "a.pdf.docx",
    ]

    mapping = plan_outputs(
        tmp_path,
        files,
        reserved={Path(".doc2ctx/INDEX.md"), Path(".doc2ctx/course.md")},
    )
    outputs = list(mapping.values())

    assert len(outputs) == len(set(outputs))
    assert ".doc2ctx/INDEX.md" not in outputs
    assert ".doc2ctx/course.md" not in outputs


def test_convert_folder_writes_beside_sources(
    tmp_path, docx_factory, pptx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    pptx_factory(tmp_path / "slides" / "b.pptx")

    report = convert_folder(tmp_path)

    assert report.converted == 2
    assert report.failed == 0
    assert (tmp_path / "a.md").exists()
    assert (tmp_path / "slides" / "b.md").exists()


def test_convert_folder_combine_markdown(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    docx_factory(tmp_path / "b.docx")

    report = convert_folder(tmp_path, combine=True)
    combined = (tmp_path / "course.md").read_text(encoding="utf-8")

    assert report.combined == tmp_path / "course.md"
    assert combined.startswith("# Combined Course")
    assert "<!-- source: a.docx -->" in combined
    assert "<!-- source: b.docx -->" in combined


def test_convert_folder_combine_plain_text(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")

    report = convert_folder(tmp_path, as_text=True, combine=True)
    combined = (tmp_path / "course.txt").read_text(encoding="utf-8")

    assert report.combined == tmp_path / "course.txt"
    assert combined.startswith("Combined Course")
    assert "Source: a.docx" in combined
    assert "<!--" not in combined


def test_convert_folder_combine_reserves_course_output(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "course.docx")

    report = convert_folder(tmp_path, combine=True)

    combined = (tmp_path / "course.md").read_text(encoding="utf-8")
    assert report.combined == tmp_path / "course.md"
    assert (tmp_path / "course.docx.md").exists()
    assert "<!-- source: course.docx -->" in combined


def test_convert_folder_combine_requires_force(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    course = tmp_path / "course.md"
    course.write_text("keep", encoding="utf-8")

    report = convert_folder(tmp_path, combine=True)

    assert report.failed == 1
    assert report.combined is None
    assert course.read_text(encoding="utf-8") == "keep"
    assert (tmp_path / "a.md").exists()


def test_convert_folder_combine_preserves_output_after_failure(
    tmp_path, docx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    (tmp_path / "a.md").write_text("keep", encoding="utf-8")
    course = tmp_path / "course.md"
    course.write_text("old", encoding="utf-8")

    report = convert_folder(tmp_path, combine=True)

    assert report.failed == 1
    assert report.combined is None
    assert course.read_text(encoding="utf-8") == "old"


def test_convert_folder_combine_force_overwrites(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    course = tmp_path / "course.md"
    course.write_text("old", encoding="utf-8")

    report = convert_folder(tmp_path, combine=True, force=True)

    assert report.combined == course
    assert "<!-- source: a.docx -->" in course.read_text(encoding="utf-8")


def test_convert_folder_split_writes_parts(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx", title=None, sections=("Alpha", "Beta"))

    report = convert_folder(tmp_path, split=True)

    assert report.converted == 1
    assert not (tmp_path / "a.md").exists()
    assert (tmp_path / "a-01-alpha.md").exists()
    assert (tmp_path / "a-02-beta.md").exists()


def test_convert_folder_reports_existing_output(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    docx_factory(tmp_path / "b.docx")
    existing = tmp_path / "a.md"
    existing.write_text("keep", encoding="utf-8")

    report = convert_folder(tmp_path)

    assert report.failed == 1
    assert report.converted == 1
    assert existing.read_text(encoding="utf-8") == "keep"
    assert (tmp_path / "b.md").exists()


def test_convert_folder_empty_document(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "empty.docx", empty=True)

    report = convert_folder(tmp_path)

    assert report.converted == 0
    assert report.counts["empty"] == 1
    assert not (tmp_path / "empty.md").exists()


def test_sync_disambiguates_colliding_source_names(
    tmp_path, docx_factory, pptx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    pptx_factory(tmp_path / "a.pptx")

    sync_folder(tmp_path)

    assert (tmp_path / ".doc2ctx" / "a.docx.md").exists()
    assert (tmp_path / ".doc2ctx" / "a.pptx.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))
    assert set(cache.entries) == {"a.docx", "a.pptx"}


def test_sync_initial_creates_cache_output_and_index(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")

    report = sync_folder(tmp_path)

    assert report.converted == 1
    assert report.counts["new"] == 1
    assert (tmp_path / ".doc2ctx" / "a.md").exists()
    assert (tmp_path / ".doc2ctx" / "INDEX.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))
    assert cache.config_matches
    assert "a.docx" in cache.entries


def test_second_sync_uses_cache(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)
    output = tmp_path / ".doc2ctx" / "a.md"
    before = output.stat().st_mtime_ns

    report = sync_folder(tmp_path)

    assert report.converted == 0
    assert report.cached == 1
    assert output.stat().st_mtime_ns == before


def test_sync_detects_changed_and_removed_sources(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)
    docx_factory(source, sections=("Alpha", "Beta", "Gamma"))

    report = sync_folder(tmp_path)
    assert report.counts["changed"] == 1

    source.unlink()
    report = sync_folder(tmp_path)
    assert report.counts["removed"] == 1
    assert not (tmp_path / ".doc2ctx" / "a.md").exists()
    assert "a.docx" not in load_cache(tmp_path, cache_config("gpt-4o", "auto")).entries


def test_sync_split_parts_index_and_cache(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx", title=None, sections=("Alpha", "Beta", "Gamma"))

    report = sync_folder(tmp_path, split=True)
    index = (tmp_path / ".doc2ctx" / "INDEX.md").read_text(encoding="utf-8")
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", split=True))

    assert report.converted == 1
    assert len(cache.entries["a.docx"].parts) == 3
    assert cache.entries["a.docx"].split is True
    assert "(1/3)" in index
    assert "(3/3)" in index
    assert "a-01-alpha.md" in index


def test_sync_switches_between_split_and_unsplit(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx", title=None, sections=("Alpha", "Beta"))
    sync_folder(tmp_path, split=True)
    assert not (tmp_path / ".doc2ctx" / "a.md").exists()

    sync_folder(tmp_path, split=False)
    assert (tmp_path / ".doc2ctx" / "a.md").exists()
    assert not (tmp_path / ".doc2ctx" / "a-01-alpha.md").exists()

    sync_folder(tmp_path, split=True)
    assert not (tmp_path / ".doc2ctx" / "a.md").exists()
    assert (tmp_path / ".doc2ctx" / "a-01-alpha.md").exists()


def test_sync_combine_includes_all_sources(
    tmp_path, docx_factory, pptx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    pptx_factory(tmp_path / "b.pptx")

    first = sync_folder(tmp_path, combine=True)
    combined = (tmp_path / ".doc2ctx" / "course.md").read_text(encoding="utf-8")

    assert first.combined == tmp_path / ".doc2ctx" / "course.md"
    assert "<!-- source: a.docx -->" in combined
    assert "<!-- source: b.pptx -->" in combined

    second = sync_folder(tmp_path, combine=True)
    assert second.cached == 2
    assert second.combined == first.combined


def test_sync_combine_removes_stale_course_when_empty(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path, combine=True)
    course = tmp_path / ".doc2ctx" / "course.md"
    assert course.exists()

    source.unlink()
    report = sync_folder(tmp_path, combine=True)

    assert report.counts["removed"] == 1
    assert not course.exists()


def test_convert_folder_combine_removes_stale_course_when_empty(
    tmp_path, docx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    convert_folder(tmp_path, combine=True)
    course = tmp_path / "course.md"
    assert course.exists()
    (tmp_path / "a.docx").unlink()

    report = convert_folder(tmp_path, combine=True)

    assert report.converted == 0
    assert not course.exists()


def test_convert_folder_combine_preserves_user_course_file(
    tmp_path, docx_factory
) -> None:
    docx_factory(tmp_path / "empty.docx", empty=True)
    course = tmp_path / "course.md"
    original = "# Combined Course\nmy precious notes"
    course.write_text(original, encoding="utf-8")

    report = convert_folder(tmp_path, combine=True)

    assert course.read_text(encoding="utf-8") == original
    assert report.combined is None
    assert any("kept existing file" in item for item in report.warnings)


def test_convert_folder_combine_preserves_undecodable_course_file(
    tmp_path, docx_factory
) -> None:
    docx_factory(tmp_path / "empty.docx", empty=True)
    course = tmp_path / "course.md"
    original = b"\xff\xfe\x00bad"
    course.write_bytes(original)

    report = convert_folder(tmp_path, combine=True)

    assert course.read_bytes() == original
    assert report.combined is None
    assert any("kept existing file" in item for item in report.warnings)


def test_convert_folder_combine_preserves_file_mentioning_generator(
    tmp_path, docx_factory
) -> None:
    docx_factory(tmp_path / "empty.docx", empty=True)
    course = tmp_path / "course.md"
    original = "# Combined Course\nGenerated by doc2ctx is a great tool\n"
    course.write_text(original, encoding="utf-8")

    report = convert_folder(tmp_path, combine=True)

    assert course.read_text(encoding="utf-8") == original
    assert report.combined is None
    assert any("kept existing file" in item for item in report.warnings)


def test_sync_combine_preserves_user_course_file(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    course = tmp_path / ".doc2ctx" / "course.md"
    course.parent.mkdir()
    original = "# Combined Course\nmy precious notes"
    course.write_text(original, encoding="utf-8")

    report = sync_folder(tmp_path, combine=True)

    assert course.read_text(encoding="utf-8") == original
    assert report.combined is None
    assert any("kept existing file" in item for item in report.warnings)


def test_sync_reserves_generated_index_name(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "INDEX.docx")

    sync_folder(tmp_path)

    assert (tmp_path / ".doc2ctx" / "INDEX.docx.md").exists()
    index = (tmp_path / ".doc2ctx" / "INDEX.md").read_text(encoding="utf-8")
    assert "# Document Index" in index
    assert "INDEX.docx" in index


def test_sync_combine_reserves_course_output(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "course.docx")

    report = sync_folder(tmp_path, combine=True)

    assert (tmp_path / ".doc2ctx" / "course.docx.md").exists()
    assert report.combined == tmp_path / ".doc2ctx" / "course.md"


def test_failed_reconversion_preserves_previous_split_output(
    tmp_path, docx_factory
) -> None:
    source = docx_factory(tmp_path / "a.docx", title=None, sections=("Alpha", "Beta"))
    sync_folder(tmp_path, split=True)
    output = tmp_path / ".doc2ctx" / "a-01-alpha.md"
    assert output.exists()

    source.write_bytes(b"broken")

    report = sync_folder(tmp_path, split=True)
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", split=True))

    assert report.failed == 1
    assert output.exists()
    assert "a.docx" in cache.entries
    assert cache.entries["a.docx"].split is True


def test_sync_removal_does_not_delete_new_reused_output(
    tmp_path, docx_factory, pptx_factory
) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)
    (tmp_path / "a.docx").unlink()
    pptx_factory(tmp_path / "a.pptx")

    report = sync_folder(tmp_path)

    assert report.counts["removed"] == 1
    assert (tmp_path / ".doc2ctx" / "a.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto"))
    assert set(cache.entries) == {"a.pptx"}


def test_sync_reconverts_when_ocr_settings_change(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)

    report = sync_folder(tmp_path, ocr=True, ocr_lang="eng")

    assert report.converted == 1
    cache = load_cache(
        tmp_path, cache_config("gpt-4o", "auto", ocr=True, ocr_lang="eng")
    )
    assert cache.config_matches
    assert "a.docx" in cache.entries


def test_failed_reconversion_under_changed_config_not_cached(
    tmp_path, docx_factory
) -> None:
    source = docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)
    output = tmp_path / ".doc2ctx" / "a.md"
    assert output.exists()
    source.write_bytes(b"broken")

    report = sync_folder(tmp_path, ocr=True)
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", ocr=True))

    assert report.failed == 1
    assert cache.config_matches
    assert "a.docx" not in cache.entries
    assert not output.exists()


def test_sync_reconverts_when_ocr_language_changes(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path, ocr=True, ocr_lang="eng")

    report = sync_folder(tmp_path, ocr=True, ocr_lang="ben")
    assert report.converted == 1

    cached = sync_folder(tmp_path, ocr=True, ocr_lang="eng")
    assert cached.converted == 1
    assert cached.cached == 0


def test_sync_ignores_ocr_language_without_ocr(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path)

    report = sync_folder(tmp_path, ocr_lang="ben")

    assert report.cached == 1


def test_sync_reconverts_when_ocr_engine_changes(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    sync_folder(tmp_path, ocr=True, ocr_engine="tesseract")

    report = sync_folder(tmp_path, ocr=True, ocr_engine="rapidocr")

    assert report.converted == 1
    cached = sync_folder(tmp_path, ocr=True, ocr_engine="rapidocr")
    assert cached.converted == 0
    assert cached.cached == 1


def test_convert_folder_reports_progress(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    docx_factory(tmp_path / "b.docx")
    calls: list[tuple[int, int, str]] = []

    convert_folder(tmp_path, progress=lambda *args: calls.append(args))

    assert calls[0] == (0, 2, "starting")
    assert calls[-1] == (2, 2, "done")
    assert any(
        completed == 1 and total == 2 and label.startswith("converted ")
        for completed, total, label in calls
    )


def test_convert_folder_progress_reports_failures(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    (tmp_path / "a.md").write_text("keep", encoding="utf-8")
    calls: list[tuple[int, int, str]] = []

    convert_folder(tmp_path, progress=lambda *args: calls.append(args))

    assert calls[0] == (0, 1, "starting")
    assert (1, 1, "failed a.docx") in calls
    assert calls[-1] == (1, 1, "done")


def test_sync_folder_reports_progress(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    calls: list[tuple[int, int, str]] = []

    sync_folder(tmp_path, progress=lambda *args: calls.append(args))

    assert calls[0] == (0, 3, "starting")
    assert (1, 3, "new a.docx") in calls
    assert (2, 3, "cache saved") in calls
    assert (2, 3, "writing index") in calls
    assert calls[-1] == (3, 3, "done")

    calls.clear()
    sync_folder(tmp_path, progress=lambda *args: calls.append(args))
    assert (1, 3, "cached a.docx") in calls


def test_sync_folder_combine_progress_steps(tmp_path, docx_factory) -> None:
    docx_factory(tmp_path / "a.docx")
    calls: list[tuple[int, int, str]] = []

    sync_folder(tmp_path, combine=True, progress=lambda *args: calls.append(args))

    assert calls[0] == (0, 4, "starting")
    assert (2, 4, "combining") in calls
    assert (3, 4, "combined") in calls
    assert calls[-1] == (4, 4, "done")
