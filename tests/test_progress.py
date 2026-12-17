"""Terminal progress bar tests."""

from __future__ import annotations

from io import StringIO

from doc2ctx.progress import (
    LiveProgress,
    ProgressBar,
    progress_enabled,
    render_bar,
)


class FakeTTY(StringIO):
    def isatty(self) -> bool:
        return True


def test_render_bar_boundaries() -> None:
    assert render_bar(0, 10) == "[----------]"
    assert render_bar(0.5, 10) == "[#####-----]"
    assert render_bar(1, 10) == "[##########]"
    assert render_bar(-1, 10) == "[----------]"
    assert render_bar(2, 10) == "[##########]"


def test_progress_bar_draws_percentage_and_count() -> None:
    stream = StringIO()
    bar = ProgressBar(4, stream=stream, columns=80, width=10)

    bar.start("starting")
    assert "\r  [----------]   0% 0/4  starting" in stream.getvalue()

    bar.update(2, "a.docx")
    assert "\r  [#####-----]  50% 2/4  a.docx" in stream.getvalue()

    bar.finish("done")
    assert "\r  [##########] 100% 4/4  done" in stream.getvalue()
    assert stream.getvalue().endswith("\n")


def test_progress_bar_truncates_label_and_keeps_percentage() -> None:
    stream = StringIO()
    bar = ProgressBar(2, stream=stream, columns=30, width=10)

    bar.update(1, "a-very-long-file-name.docx")
    output = stream.getvalue()

    assert "50%" in output
    assert "1/2" in output
    assert "a-very-long-file-name.docx" not in output
    assert len(output) <= 31


def test_progress_bar_shows_100_percent_with_zero_total() -> None:
    stream = StringIO()
    bar = ProgressBar(0, stream=stream, width=4, columns=40)

    bar.finish()

    output = stream.getvalue()
    assert "100%" in output
    assert "0/0" not in output
    assert output.endswith("\n")


def test_progress_bar_disabled_writes_nothing() -> None:
    stream = StringIO()
    bar = ProgressBar(2, stream=stream, enabled=False)

    bar.start()
    bar.update(1, "a.docx")
    bar.finish()

    assert stream.getvalue() == ""


def test_progress_enabled_detects_tty_and_overrides(monkeypatch) -> None:
    monkeypatch.delenv("DOC2CTX_NO_PROGRESS", raising=False)

    assert progress_enabled(FakeTTY()) is True
    assert progress_enabled(StringIO()) is False
    assert progress_enabled(FakeTTY(), disabled=True) is False


def test_progress_enabled_respects_environment(monkeypatch) -> None:
    monkeypatch.setenv("DOC2CTX_NO_PROGRESS", "1")
    assert progress_enabled(FakeTTY()) is False

    monkeypatch.setenv("DOC2CTX_NO_PROGRESS", "0")
    assert progress_enabled(FakeTTY()) is True


def test_live_progress_lazily_creates_bar() -> None:
    stream = StringIO()
    live = LiveProgress(stream=stream, label="sync")

    live(0, 0, "starting")
    assert stream.getvalue() == ""

    live(1, 2, "a.docx")
    assert "50%" in stream.getvalue()
    assert "1/2" in stream.getvalue()
    assert "a.docx" in stream.getvalue()

    live.close()
    assert stream.getvalue().endswith("\n")


def test_live_progress_disabled_writes_nothing() -> None:
    stream = StringIO()
    live = LiveProgress(enabled=False, stream=stream)

    live(1, 2, "a.docx")
    live.close()

    assert stream.getvalue() == ""


def test_progress_bar_abort_keeps_current_percentage() -> None:
    stream = StringIO()
    bar = ProgressBar(100, stream=stream, columns=80, width=10)

    bar.start()
    bar.update(40, "extracting")
    stream.seek(0)
    stream.truncate(0)
    bar.abort("failed")

    output = stream.getvalue()
    assert "40%" in output
    assert "failed" in output
    assert "100%" not in output
    assert output.endswith("\n")


class BrokenTTY(StringIO):
    def isatty(self) -> bool:
        raise OSError("closed")


class BrokenStream(StringIO):
    def write(self, text: str) -> int:
        raise OSError("no tty")


def test_progress_bar_zero_total_starts_at_zero() -> None:
    stream = StringIO()
    bar = ProgressBar(0, stream=stream, columns=40)

    bar.start()

    assert "0%" in stream.getvalue()
    assert "100%" not in stream.getvalue()


def test_progress_bar_finish_and_abort_are_idempotent() -> None:
    stream = StringIO()
    bar = ProgressBar(2, stream=stream, columns=80)

    bar.start()
    bar.finish()
    bar.finish()
    bar.abort()
    bar.update(1, "ignored")
    bar.close()

    output = stream.getvalue()
    assert output.count("\n") == 1
    assert "ignored" not in output


def test_progress_bar_sanitizes_control_characters() -> None:
    stream = StringIO()
    bar = ProgressBar(1, stream=stream, columns=80)

    bar.update(1, "a\nb\rc")

    output = stream.getvalue()
    assert "a b c" in output
    assert "\n" not in output


def test_progress_bar_write_failure_disables_bar() -> None:
    bar = ProgressBar(2, stream=BrokenStream())

    bar.update(1, "a.docx")
    assert bar.enabled is False

    bar.finish()


def test_progress_bar_narrow_terminal_keeps_percentage() -> None:
    stream = StringIO()
    bar = ProgressBar(1000, stream=stream, columns=12, width=10)

    bar.update(500, "label")

    output = stream.getvalue()
    assert "50%" in output
    assert "1000" not in output
    assert len(output) <= 13


def test_progress_enabled_handles_env_values(monkeypatch) -> None:
    monkeypatch.setenv("DOC2CTX_NO_PROGRESS", "false")
    assert progress_enabled(FakeTTY()) is True

    monkeypatch.setenv("DOC2CTX_NO_PROGRESS", " yes ")
    assert progress_enabled(FakeTTY()) is False

    monkeypatch.delenv("DOC2CTX_NO_PROGRESS", raising=False)
    assert progress_enabled(BrokenTTY()) is False


def test_live_progress_close_does_not_force_completion() -> None:
    stream = StringIO()
    live = LiveProgress(stream=stream)

    live(1, 3, "a.docx")
    live.close()

    output = stream.getvalue()
    assert "33%" in output
    assert "100%" not in output
    assert output.endswith("\n")


def test_live_progress_recreates_bar_when_total_changes() -> None:
    stream = StringIO()
    live = LiveProgress(stream=stream)

    live(1, 2, "a.docx")
    live(1, 3, "b.docx")
    live.close()

    output = stream.getvalue()
    assert "50%" in output
    assert "33%" in output


def test_progress_bar_truncates_wide_labels_to_terminal_width() -> None:
    stream = StringIO()
    bar = ProgressBar(1, stream=stream, columns=40, width=4)

    bar.update(1, "文档" * 20)

    line = stream.getvalue().split("\r")[-1]
    display_width = sum(2 if ord(char) > 127 else 1 for char in line)
    assert "100%" in line
    assert "..." in line
    assert display_width <= 40


def test_progress_bar_sanitizes_c1_and_surrogate_characters() -> None:
    stream = StringIO()
    bar = ProgressBar(1, stream=stream, columns=80)

    bar.update(1, "a\x9b\udc80b")

    output = stream.getvalue()
    assert "a  b" in output
    assert "\x9b" not in output
    assert "\udc80" not in output


def test_progress_percentage_does_not_reach_100_before_completion() -> None:
    stream = StringIO()
    bar = ProgressBar(1000, stream=stream, columns=80, width=10)

    bar.update(999, "almost")

    output = stream.getvalue()
    assert "99%" in output
    assert "100%" not in output
    assert "[#########-]" in output
