"""Add the doc2md instruction block to AGENTS.md and CLAUDE.md."""

from __future__ import annotations

import re
from pathlib import Path

BEGIN = "<!-- doc2md:begin -->"
END = "<!-- doc2md:end -->"
BLOCK = f"""{BEGIN}
## Pre-converted documents

Documents are pre-converted in .doc2md/. Read INDEX.md first and open only the sections you need. Never write scripts to parse PDFs/PPTX/DOCX yourself. If a new document appears, run `doc2md sync .`.
{END}"""

TARGETS = ("AGENTS.md", "CLAUDE.md")
PATTERN = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL)


def update_instruction_file(path: Path) -> str:
    """Insert or replace the block; return ``created`` or ``updated``."""
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if PATTERN.search(text):
            updated = PATTERN.sub(BLOCK, text, count=1)
        else:
            separator = "\n\n" if text.strip() else ""
            updated = text.rstrip() + separator + BLOCK + "\n"
        path.write_text(updated, encoding="utf-8")
        return "updated"

    path.write_text(BLOCK + "\n", encoding="utf-8")
    return "created"


def update_instructions(root: Path) -> dict[str, str]:
    results: dict[str, str] = {}
    for name in TARGETS:
        results[name] = update_instruction_file(root / name)
    return results
