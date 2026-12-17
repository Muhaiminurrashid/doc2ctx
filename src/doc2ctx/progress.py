"""Lightweight terminal progress bar for long-running conversions."""

from __future__ import annotations

import os
import shutil
import sys
import unicodedata
from typing import Callable, TextIO

BAR_WIDTH = 24

ProgressCallback = Callable[[int, int, str], None]


def progress_enabled(
    stream: TextIO | None = None,
    *,
    disabled: bool = False,
) -> bool:
    """Return True when a live progress bar should be drawn."""
    if disabled:
        return False
    value = os.environ.get("DOC2CTX_NO_PROGRESS", "").strip().lower()
    if value and value not in ("0", "false", "no", "off"):
        return False
    stream = sys.stderr if stream is None else stream
    if stream is None:
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError, ValueError):
        return False


def render_bar(fraction: float, width: int = BAR_WIDTH) -> str:
    """Render a fixed-width ASCII bar for ``fraction`` in ``[0, 1]``."""
    fraction = min(1.0, max(0.0, fraction))
    filled = int(fraction * width)
    return f"[{'#' * filled}{'-' * (width - filled)}]"


def _clean_label(label: str) -> str:
    cleaned: list[str] = []
    for char in label:
        if unicodedata.category(char) in ("Cc", "Cs"):
            cleaned.append(" ")
        else:
            cleaned.append(char)
    return "".join(cleaned)


def _char_width(char: str) -> int:
    if unicodedata.combining(char) or unicodedata.category(char) in (
        "Mn",
        "Me",
        "Cf",
    ):
        return 0
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 2
    return 1


def _display_width(text: str) -> int:
    return sum(_char_width(char) for char in text)


def _truncate_label(label: str, available: int) -> str:
    label = _clean_label(label)
    if available <= 0:
        return ""
    if _display_width(label) <= available:
        return label
    if available <= 3:
        return ""
    budget = available - 3
    kept: list[str] = []
    used = 0
    for char in reversed(label):
        width = _char_width(char)
        if used + width > budget:
            break
        kept.append(char)
        used += width
    return "..." + "".join(reversed(kept))


class ProgressBar:
    """Draw ``[####----] 42% 5/12 label`` on a single terminal line."""

    def __init__(
        self,
        total: int,
        *,
        label: str = "",
        stream: TextIO | None = None,
        enabled: bool = True,
        width: int = BAR_WIDTH,
        columns: int | None = None,
    ) -> None:
        self.total = max(0, total)
        self.label = label
        self.stream = sys.stderr if stream is None else stream
        self.enabled = enabled and self.stream is not None
        self.width = max(4, width)
        self.columns = columns
        self.completed = 0
        self._last_width = 0
        self._closed = False
        self._finished = False

    def start(self, label: str | None = None) -> None:
        if self._closed:
            return
        if label is not None:
            self.label = label
        self._render()

    def update(self, completed: int, label: str | None = None) -> None:
        if self._closed:
            return
        if self.total:
            self.completed = max(0, min(completed, self.total))
        else:
            self.completed = 0
        if label is not None:
            self.label = label
        self._render()

    def advance(self, label: str | None = None) -> None:
        self.update(self.completed + 1, label)

    def finish(self, label: str | None = None) -> None:
        if self._closed:
            return
        if label is not None:
            self.label = label
        self.completed = self.total
        self._finished = True
        self._render()
        self._close_line()

    def abort(self, label: str | None = None) -> None:
        """Stop at the current percentage, for example after a failure."""
        if self._closed:
            return
        if label is not None:
            self.label = label
        self._render()
        self._close_line()

    def close(self) -> None:
        """Finish the current line without changing progress."""
        self._close_line()

    def _close_line(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.enabled:
            self._emit("\n")

    def _emit(self, text: str) -> None:
        if not self.enabled or self.stream is None:
            return
        try:
            self.stream.write(text)
            self.stream.flush()
        except (OSError, ValueError, UnicodeError):
            self.enabled = False

    def _render(self) -> None:
        if not self.enabled:
            return
        terminal_columns = (
            self.columns
            if self.columns is not None
            else shutil.get_terminal_size((80, 24)).columns
        )
        columns = max(9, terminal_columns - 1)
        if self.total:
            fraction = self.completed / self.total
            percent = self.completed * 100 // self.total
            count = f" {self.completed}/{self.total}"
        else:
            fraction = 1.0 if self._finished else 0.0
            percent = 100 if self._finished else 0
            count = ""
        fixed = 2 + 2 + 1 + 4 + len(count)
        bar_width = columns - fixed
        if bar_width < 4 and count:
            count = ""
            fixed = 2 + 2 + 1 + 4
            bar_width = columns - fixed
        bar_width = min(self.width, max(0, bar_width))
        prefix = f"  {render_bar(fraction, bar_width)} {percent:3d}%{count}"
        available = max(0, columns - len(prefix) - 2)
        label = _truncate_label(self.label, available)
        if label:
            prefix += f"  {label}"
        line_width = _display_width(prefix)
        padding = max(0, self._last_width - line_width)
        self._emit(f"\r{prefix}{' ' * padding}")
        self._last_width = line_width


class LiveProgress:
    """Adapt batch callbacks into a lazily created progress bar."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        stream: TextIO | None = None,
        label: str = "",
        width: int = BAR_WIDTH,
    ) -> None:
        self.enabled = enabled
        self.stream = stream
        self.label = label
        self.width = width
        self.bar: ProgressBar | None = None

    def __call__(self, completed: int, total: int, label: str) -> None:
        if not self.enabled or total <= 0:
            return
        if self.bar is not None and self.bar.total != total:
            self.bar.close()
            self.bar = None
        if self.bar is None:
            self.bar = ProgressBar(
                total,
                label=label or self.label,
                stream=self.stream,
                enabled=True,
                width=self.width,
            )
        self.bar.update(completed, label)

    def close(self) -> None:
        if self.bar is not None:
            self.bar.close()
            self.bar = None
