"""Approximate token counting with tiktoken."""

from __future__ import annotations

import functools

import tiktoken

DEFAULT_MODEL = "gpt-4o"


@functools.lru_cache(maxsize=8)
def _encoding(model: str):
    try:
        return tiktoken.encoding_for_model(model)
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str, model: str = DEFAULT_MODEL) -> int:
    """Return approximate token count for ``text`` under ``model``'s encoding."""
    if not text:
        return 0
    return len(_encoding(model).encode(text, disallowed_special=()))


def savings(raw: int, clean: int) -> float:
    """Percentage of tokens removed (0 when nothing was extracted)."""
    if raw <= 0:
        return 0.0
    return max(0.0, (raw - clean) / raw * 100.0)
