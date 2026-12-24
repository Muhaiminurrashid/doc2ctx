"""CLI command tests through Typer's runner."""

from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

from doc2ctx.cache import cache_config, load_cache
from doc2ctx.cli import app


def test_convert_single_file(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = runner.invoke(app, ["convert", str(source)])

    assert result.exit_code == 0
    assert "sample.docx -> sample.md" in result.output
    assert (tmp_path / "sample.md").exists()


def test_convert_requires_force_to_overwrite(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    output = tmp_path / "sample.md"
    output.write_text("keep", encoding="utf-8")

    refused = runner.invoke(app, ["convert", str(source)])
    forced = runner.invoke(app, ["convert", str(source), "--force"])

    assert refused.exit_code == 1
    assert "output exists" in refused.output
    assert forced.exit_code == 0
    assert "Sample Document" in output.read_text(encoding="utf-8")


def test_convert_folder(tmp_path, docx_factory, pptx_factory, runner) -> None:
    docx_factory(tmp_path / "a.docx")
    pptx_factory(tmp_path / "b.pptx")

    result = runner.invoke(app, ["convert", str(tmp_path)])

    assert result.exit_code == 0
    assert "2 converted" in result.output
    assert (tmp_path / "a.md").exists()
    assert (tmp_path / "b.md").exists()


def test_convert_folder_exits_nonzero_on_partial_failure(
    tmp_path, docx_factory, runner
) -> None:
    docx_factory(tmp_path / "a.docx")
    docx_factory(tmp_path / "b.docx")
    (tmp_path / "a.md").write_text("keep", encoding="utf-8")

    result = runner.invoke(app, ["convert", str(tmp_path)])

    assert result.exit_code == 1
    assert "a.docx: output exists" in result.output
    assert (tmp_path / "b.md").exists()


def test_convert_folder_split_combine_verbose(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "a.docx", title=None, sections=("Alpha", "Beta"))

    result = runner.invoke(
        app, ["convert", str(tmp_path), "--split", "--combine", "--verbose"]
    )

    assert result.exit_code == 0
    assert "combined course.md" in result.output
    assert "[2 parts]" in result.output
    assert (tmp_path / "course.md").exists()
    assert (tmp_path / "a-01-alpha.md").exists()


def test_convert_text(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = runner.invoke(app, ["convert", str(source), "--text"])

    assert result.exit_code == 0
    assert (tmp_path / "sample.txt").exists()
    assert "#" not in (tmp_path / "sample.txt").read_text(encoding="utf-8")


def test_convert_combine_requires_folder(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = runner.invoke(app, ["convert", str(source), "--combine"])

    assert result.exit_code == 1
    assert "--combine needs a folder" in result.output


def test_convert_missing_path(runner) -> None:
    result = runner.invoke(app, ["convert", "/does/not/exist"])

    assert result.exit_code == 1
    assert "no such file or folder" in result.output


def test_sync_and_summary_cached_folder(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx")

    sync_result = runner.invoke(app, ["sync", str(tmp_path)])
    summary_result = runner.invoke(app, ["summary", str(tmp_path)])

    assert sync_result.exit_code == 0
    assert "sync: 1 converted" in sync_result.output
    assert summary_result.exit_code == 0
    assert "Files in cache: 1" in summary_result.output
    assert "Raw extracted text:" in summary_result.output


def test_sync_split_combine_verbose(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))

    result = runner.invoke(
        app, ["sync", str(tmp_path), "--split", "--combine", "--verbose"]
    )

    assert result.exit_code == 0
    assert "combined course.md" in result.output
    assert "[2 parts]" in result.output
    assert (tmp_path / ".doc2ctx" / "course.md").exists()
    index = (tmp_path / ".doc2ctx" / "INDEX.md").read_text(encoding="utf-8")
    assert "(1/2)" in index

    summary = runner.invoke(app, ["summary", str(tmp_path)])
    assert summary.exit_code == 0
    assert "Files in cache: 1" in summary.output


def test_init_creates_instructions_and_preserves_split(
    tmp_path, docx_factory, runner
) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    first = runner.invoke(app, ["sync", str(tmp_path), "--split"])
    assert first.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path)])

    assert result.exit_code == 0
    assert "AGENTS.md (created)" in result.output
    assert "CLAUDE.md (created)" in result.output
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", split=True))
    assert cache.config["split"] is True
    assert cache.entries["sample.docx"].parts
    assert (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()


def test_init_split_flag(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))

    result = runner.invoke(app, ["init", str(tmp_path), "--split"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", split=True))
    assert cache.config["split"] is True


def test_init_preserves_split_when_model_changes(
    tmp_path, docx_factory, runner
) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    sync = runner.invoke(app, ["sync", str(tmp_path), "--split"])
    assert sync.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path), "--model", "other-model"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()
    assert not (tmp_path / ".doc2ctx" / "sample.md").exists()
    cache = load_cache(tmp_path, cache_config("other-model", "auto", split=True))
    assert cache.config["split"] is True


def test_init_preserves_split_when_pdf_engine_changes(
    tmp_path, docx_factory, runner
) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    sync = runner.invoke(app, ["sync", str(tmp_path), "--split"])
    assert sync.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path), "--pdf-engine", "markitdown"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()
    assert not (tmp_path / ".doc2ctx" / "sample.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "markitdown", split=True))
    assert cache.config["split"] is True


def test_init_infers_unsplit_after_model_change(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    sync = runner.invoke(app, ["sync", str(tmp_path)])
    assert sync.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path), "--model", "other-model"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample.md").exists()
    assert not (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()
    cache = load_cache(tmp_path, cache_config("other-model", "auto"))
    assert cache.config["split"] is False


def test_init_no_split_flag_replaces_parts(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    sync = runner.invoke(app, ["sync", str(tmp_path), "--split"])
    assert sync.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path), "--no-split"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample.md").exists()
    assert not (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()


def test_init_missing_folder(runner) -> None:
    result = runner.invoke(app, ["init", "/does/not/exist"])

    assert result.exit_code == 1
    assert "not a folder" in result.output


def test_summary_single_file(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = runner.invoke(app, ["summary", str(source), "--verbose"])

    assert result.exit_code == 0
    assert "Files analyzed: 1" in result.output
    assert "sample.docx" in result.output
    assert "cleaned: removed" in result.output


def test_summary_folder_without_cache(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx")

    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 0
    assert "no cache; run `doc2ctx sync .`" in result.output


def test_summary_reanalyzes_stale_cache(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    sync_result = runner.invoke(app, ["sync", str(tmp_path)])
    assert sync_result.exit_code == 0

    docx_factory(source, sections=("Alpha",))
    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 0
    assert "cache is stale" in result.output
    assert "Files analyzed: 1" in result.output
    assert "Files in cache: 1" not in result.output


def test_summary_detects_new_document(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "one.docx")
    assert runner.invoke(app, ["sync", str(tmp_path)]).exit_code == 0
    docx_factory(tmp_path / "two.docx")

    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 0
    assert "cache is stale" in result.output
    assert "Files analyzed: 2" in result.output


def test_summary_refreshes_touched_cache_entry(tmp_path, docx_factory, runner) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    assert runner.invoke(app, ["sync", str(tmp_path)]).exit_code == 0
    stat = source.stat()
    os.utime(source, (stat.st_atime, stat.st_mtime + 10))
    assert runner.invoke(app, ["sync", str(tmp_path)]).exit_code == 0

    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 0
    assert "cache is stale" not in result.output
    assert "Files in cache: 1" in result.output


def test_sync_returns_nonzero_on_conversion_failure(tmp_path, runner) -> None:
    (tmp_path / "broken.docx").write_bytes(b"broken")

    result = runner.invoke(app, ["sync", str(tmp_path)])

    assert result.exit_code == 1
    assert "1 failed" in result.output
    assert "warning:" in result.output


def test_init_returns_nonzero_on_conversion_failure(tmp_path, runner) -> None:
    (tmp_path / "broken.docx").write_bytes(b"broken")

    result = runner.invoke(app, ["init", str(tmp_path)])

    assert result.exit_code == 1
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "CLAUDE.md").exists()


def test_summary_empty_folder(tmp_path, runner) -> None:
    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 1
    assert "no documents found" in result.output


def _install_fake_tesseract(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 0, stdout=b"OCR CLI text\f", stderr=b""
        )

    monkeypatch.setattr(
        "doc2ctx.extractors.pdf.shutil.which", lambda name: "/usr/bin/tesseract"
    )
    monkeypatch.setattr("doc2ctx.extractors.pdf.subprocess.run", fake_run)


def test_convert_ocr(tmp_path, pdf_factory, runner, monkeypatch) -> None:
    source = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(monkeypatch)

    result = runner.invoke(
        app, ["convert", str(source), "--ocr", "--ocr-lang", "eng+ben"]
    )

    assert result.exit_code == 0
    assert "scan.pdf -> scan.md" in result.output
    assert "OCR CLI text" in (tmp_path / "scan.md").read_text(encoding="utf-8")


def _install_fake_rapidocr_cli(monkeypatch) -> None:
    class FakeRapidOCR:
        def __call__(self, png):
            return SimpleNamespace(txts=("Rapid CLI text",))

    monkeypatch.setattr(
        "doc2ctx.extractors.pdf._create_rapidocr", lambda lang: FakeRapidOCR()
    )
    monkeypatch.setattr("doc2ctx.extractors.pdf.shutil.which", lambda name: None)


def test_convert_ocr_with_rapidocr(tmp_path, pdf_factory, runner, monkeypatch) -> None:
    source = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_rapidocr_cli(monkeypatch)

    result = runner.invoke(
        app, ["convert", str(source), "--ocr", "--ocr-engine", " RAPIDOCR "]
    )

    assert result.exit_code == 0
    assert "Rapid CLI text" in (tmp_path / "scan.md").read_text(encoding="utf-8")


def test_convert_ocr_rejects_unknown_engine(tmp_path, pdf_factory, runner) -> None:
    source = pdf_factory(tmp_path / "scan.pdf", pages=("",))

    result = runner.invoke(
        app, ["convert", str(source), "--ocr", "--ocr-engine", "nope"]
    )

    assert result.exit_code == 1
    assert "unknown OCR engine" in result.output


def test_sync_ocr_updates_cache_config(
    tmp_path, pdf_factory, runner, monkeypatch
) -> None:
    pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(monkeypatch)

    result = runner.invoke(app, ["sync", str(tmp_path), "--ocr"])

    assert result.exit_code == 0
    assert "sync: 1 converted" in result.output
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", ocr=True))
    assert cache.config_matches
    assert "scan.pdf" in cache.entries
    assert "OCR CLI text" in (tmp_path / ".doc2ctx" / "scan.md").read_text(
        encoding="utf-8"
    )


def test_sync_ocr_engine_updates_cache_config(
    tmp_path, pdf_factory, runner, monkeypatch
) -> None:
    pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(monkeypatch)

    result = runner.invoke(
        app, ["sync", str(tmp_path), "--ocr", "--ocr-engine", "tesseract"]
    )

    assert result.exit_code == 0
    cache = load_cache(
        tmp_path,
        cache_config("gpt-4o", "auto", ocr=True, ocr_engine="tesseract"),
    )
    assert cache.config_matches
    assert cache.config["ocr_engine"] == "tesseract"


def test_summary_ocr(tmp_path, pdf_factory, runner, monkeypatch) -> None:
    source = pdf_factory(tmp_path / "scan.pdf", pages=("",))
    _install_fake_tesseract(monkeypatch)

    result = runner.invoke(app, ["summary", str(source), "--ocr"])

    assert result.exit_code == 0
    assert "Files analyzed: 1" in result.output


def test_convert_ocr_rejects_markitdown(tmp_path, pdf_factory, runner) -> None:
    source = pdf_factory(tmp_path / "scan.pdf", pages=("",))

    result = runner.invoke(
        app,
        ["convert", str(source), "--ocr", "--pdf-engine", "markitdown"],
    )

    assert result.exit_code == 1
    assert "OCR requires the pymupdf4llm" in result.output


def test_ocr_rejects_markitdown_across_commands(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx")
    commands = [
        ["convert", str(tmp_path), "--ocr", "--pdf-engine", "markitdown"],
        ["sync", str(tmp_path), "--ocr", "--pdf-engine", "markitdown"],
        ["init", str(tmp_path), "--ocr", "--pdf-engine", "markitdown"],
        ["summary", str(tmp_path), "--ocr", "--pdf-engine", "markitdown"],
    ]

    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 1
        assert "OCR requires the pymupdf4llm" in result.output


def test_init_preserves_split_when_ocr_changes(tmp_path, docx_factory, runner) -> None:
    docx_factory(tmp_path / "sample.docx", title=None, sections=("Alpha", "Beta"))
    sync = runner.invoke(app, ["sync", str(tmp_path), "--split"])
    assert sync.exit_code == 0

    result = runner.invoke(app, ["init", str(tmp_path), "--ocr"])

    assert result.exit_code == 0
    assert (tmp_path / ".doc2ctx" / "sample-01-alpha.md").exists()
    assert not (tmp_path / ".doc2ctx" / "sample.md").exists()
    cache = load_cache(tmp_path, cache_config("gpt-4o", "auto", split=True, ocr=True))
    assert cache.config["split"] is True
    assert cache.config["ocr"] is True


def test_convert_folder_shows_progress(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    docx_factory(tmp_path / "a.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["convert", str(tmp_path)])

    assert result.exit_code == 0
    assert "\r" in result.stderr
    assert "100%" in result.stderr
    assert "converted a.docx" in result.stderr


def test_convert_folder_no_progress_flag(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    docx_factory(tmp_path / "a.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["convert", str(tmp_path), "--no-progress"])

    assert result.exit_code == 0
    assert "\r" not in result.stderr
    assert "%" not in result.stderr


def test_sync_shows_progress(tmp_path, docx_factory, runner, monkeypatch) -> None:
    docx_factory(tmp_path / "a.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["sync", str(tmp_path)])

    assert result.exit_code == 0
    assert "new a.docx" in result.stderr
    assert "100%" in result.stderr


def test_init_shows_progress(tmp_path, docx_factory, runner, monkeypatch) -> None:
    docx_factory(tmp_path / "a.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["init", str(tmp_path)])

    assert result.exit_code == 0
    assert "new a.docx" in result.stderr
    assert "100%" in result.stderr


def test_summary_folder_shows_progress(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    folder = tmp_path / "fresh"
    docx_factory(folder / "a.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["summary", str(folder)])

    assert result.exit_code == 0
    assert "analyzed a.docx" in result.stderr
    assert "100%" in result.stderr


def test_summary_multiple_files_shows_progress(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    first = docx_factory(tmp_path / "one.docx")
    second = docx_factory(tmp_path / "two.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["summary", str(first), str(second)])

    assert result.exit_code == 0
    assert "analyzed one.docx" in result.stderr
    assert "analyzed two.docx" in result.stderr
    assert "100%" in result.stderr


def test_convert_single_file_shows_progress(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["convert", str(source)])

    assert result.exit_code == 0
    assert "extracting" in result.stderr
    assert "cleaning" in result.stderr
    assert "writing" in result.stderr
    assert "100%" in result.stderr


def test_convert_single_file_progress_aborts_on_failure(
    tmp_path, runner, monkeypatch
) -> None:
    source = tmp_path / "broken.docx"
    source.write_bytes(b"broken")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["convert", str(source)])

    assert result.exit_code == 1
    assert "failed" in result.stderr
    assert "100%" not in result.stderr


def test_no_progress_flag_on_folder_commands(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    folder = tmp_path / "project"
    docx_factory(folder / "one.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    for args in (
        ["convert", str(folder), "--no-progress"],
        ["sync", str(folder), "--no-progress"],
        ["init", str(folder), "--no-progress"],
        ["summary", str(folder), "--no-progress"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 0
        assert "\r" not in result.stderr
        assert "%" not in result.stderr


def test_progress_bar_closes_before_warnings(tmp_path, runner, monkeypatch) -> None:
    (tmp_path / "broken.docx").write_bytes(b"broken")
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["sync", str(tmp_path)])

    assert result.exit_code == 1
    assert "\n  warning:" in result.stderr


def test_summary_with_current_cache_shows_no_bar(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    docx_factory(tmp_path / "one.docx")
    assert runner.invoke(app, ["sync", str(tmp_path)]).exit_code == 0
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["summary", str(tmp_path)])

    assert result.exit_code == 0
    assert "\r" not in result.stderr
    assert "Files in cache: 1" in result.output


def test_convert_empty_folder_shows_no_bar(tmp_path, runner, monkeypatch) -> None:
    monkeypatch.setattr(
        "doc2ctx.cli.progress_enabled", lambda *, disabled=False: not disabled
    )

    result = runner.invoke(app, ["convert", str(tmp_path)])

    assert result.exit_code == 0
    assert "\r" not in result.stderr


def test_update_check_runs_by_default_and_no_update_disables(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    calls: list[bool] = []

    def fake_prepare(*, disabled: bool = False):
        calls.append(disabled)
        return None

    monkeypatch.setattr("doc2ctx.cli.prepare_update", fake_prepare)

    first = runner.invoke(app, ["convert", str(source)])
    second = runner.invoke(app, ["--no-update", "convert", str(source), "--force"])

    assert first.exit_code == 0
    assert second.exit_code == 0
    assert calls == [False, True]


def test_update_notice_prints_to_stderr(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    monkeypatch.setattr(
        "doc2ctx.cli.prepare_update",
        lambda *, disabled=False: "doc2ctx updated to 0.9.0",
    )

    result = runner.invoke(app, ["convert", str(source)])

    assert result.exit_code == 0
    assert "doc2ctx updated to 0.9.0" in result.stderr


def test_update_check_failure_never_breaks_command(
    tmp_path, docx_factory, runner, monkeypatch
) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    def broken(*, disabled: bool = False):
        raise RuntimeError("update check broke")

    monkeypatch.setattr("doc2ctx.cli.prepare_update", broken)

    result = runner.invoke(app, ["convert", str(source)])

    assert result.exit_code == 0
    assert "sample.docx -> sample.md" in result.output
