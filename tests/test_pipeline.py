"""Conversion pipeline tests."""

from __future__ import annotations

import pytest

from doc2ctx.model import ConversionError
from doc2ctx.pipeline import analyze_file, convert_file


def test_convert_docx_writes_markdown(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = convert_file(source)

    assert result.output == tmp_path / "sample.md"
    assert result.output.exists()
    assert "# Sample Document" in result.output.read_text(encoding="utf-8")
    assert result.page_count == 1
    assert result.raw_tokens > 0
    assert result.clean_tokens > 0
    assert result.parts == []


def test_convert_text_writes_plain_text(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = convert_file(source, as_text=True)
    text = result.output.read_text(encoding="utf-8")

    assert result.output.suffix == ".txt"
    assert "#" not in text
    assert "**" not in text
    assert "<!--" not in text
    assert "Sample Document" in text


def test_convert_split_docx_writes_parts_and_removes_base(
    tmp_path, docx_factory
) -> None:
    source = docx_factory(tmp_path / "sample.docx", title=None)

    result = convert_file(source, split=True)

    assert not (tmp_path / "sample.md").exists()
    assert [part.output.name for part in result.parts] == [
        "sample-01-alpha.md",
        "sample-02-beta.md",
    ]
    assert result.parts[0].title == "Alpha"
    assert result.parts[0].pages == 1
    assert result.parts[1].pages == 1
    assert all(part.output.exists() for part in result.parts)
    assert "Alpha body text" in result.parts[0].output.read_text(encoding="utf-8")


def test_convert_split_text_uses_txt_parts(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx", title=None)

    result = convert_file(source, as_text=True, split=True)

    assert [part.output.name for part in result.parts] == [
        "sample-01-alpha.txt",
        "sample-02-beta.txt",
    ]
    text = result.parts[0].output.read_text(encoding="utf-8")
    assert "#" not in text
    assert "<!--" not in text


def test_convert_custom_output_path(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    output = tmp_path / "nested" / "custom.md"

    result = convert_file(source, output=output)

    assert result.output == output
    assert output.exists()


def test_convert_refuses_existing_output(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    output = tmp_path / "sample.md"
    output.write_text("keep", encoding="utf-8")

    with pytest.raises(ConversionError, match="output exists"):
        convert_file(source)

    assert output.read_text(encoding="utf-8") == "keep"


def test_convert_force_overwrites_existing_output(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    output = tmp_path / "sample.md"
    output.write_text("keep", encoding="utf-8")

    result = convert_file(source, force=True)

    assert result.output == output
    assert "Sample Document" in output.read_text(encoding="utf-8")


def test_convert_split_refuses_conflict_before_writing_parts(
    tmp_path, docx_factory
) -> None:
    source = docx_factory(tmp_path / "sample.docx", title=None)
    conflict = tmp_path / "sample-02-beta.md"
    conflict.write_text("keep", encoding="utf-8")

    with pytest.raises(ConversionError, match="sample-02-beta.md"):
        convert_file(source, split=True)

    assert not (tmp_path / "sample-01-alpha.md").exists()
    assert conflict.read_text(encoding="utf-8") == "keep"


def test_convert_empty_document_writes_nothing(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "empty.docx", empty=True)

    result = convert_file(source)

    assert result.markdown == ""
    assert not result.output.exists()
    assert any("no text extracted" in item for item in result.warnings)


def test_analyze_file_does_not_write(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    result = analyze_file(source)

    assert result.markdown
    assert not result.output.exists()
    assert result.parts == []


def test_convert_file_reports_stages(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    stages: list[tuple[int, str]] = []

    convert_file(
        source,
        on_stage=lambda percent, label: stages.append((percent, label)),
    )

    assert stages[0] == (5, "extracting")
    assert (55, "cleaning") in stages
    assert (80, "writing") in stages
    assert (90, "counting") in stages
    assert stages[-1] == (100, "done")


def test_analyze_file_reports_stages(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    stages: list[tuple[int, str]] = []

    analyze_file(
        source,
        on_stage=lambda percent, label: stages.append((percent, label)),
    )

    assert (80, "analyzing") in stages
    assert stages[-1] == (100, "done")


def test_convert_file_ignores_stage_callback_errors(tmp_path, docx_factory) -> None:
    source = docx_factory(tmp_path / "sample.docx")

    def broken(percent: int, label: str) -> None:
        raise RuntimeError("ui broke")

    result = convert_file(source, on_stage=broken)

    assert result.output.exists()
    assert "Sample Document" in result.output.read_text(encoding="utf-8")


def test_convert_file_failure_does_not_report_writing_stage(
    tmp_path, docx_factory
) -> None:
    source = docx_factory(tmp_path / "sample.docx")
    (tmp_path / "sample.md").write_text("keep", encoding="utf-8")
    stages: list[tuple[int, str]] = []

    with pytest.raises(ConversionError, match="output exists"):
        convert_file(
            source,
            on_stage=lambda percent, label: stages.append((percent, label)),
        )

    assert stages[0] == (5, "extracting")
    assert (80, "writing") not in stages
