"""Content-hash cache stored in ``<project>/.doc2md/cache.json``."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

CACHE_DIR = ".doc2md"
CACHE_FILE = "cache.json"
CACHE_VERSION = 1
CHUNK = 1024 * 1024


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_dir(root: Path) -> Path:
    return root.resolve() / CACHE_DIR


def cache_path(root: Path) -> Path:
    return cache_dir(root) / CACHE_FILE


def cache_config(model: str, pdf_engine: str) -> dict:
    return {"doc2md": __version__, "model": model, "pdf_engine": pdf_engine}


@dataclass
class CacheEntry:
    hash: str
    size: int
    mtime: float
    output: str
    pages: int
    label: str
    headings: list[str] = field(default_factory=list)
    raw_tokens: int = 0
    clean_tokens: int = 0
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "CacheEntry":
        return cls(
            hash=str(data["hash"]),
            size=int(data.get("size", 0)),
            mtime=float(data.get("mtime", 0.0)),
            output=str(data["output"]),
            pages=int(data.get("pages", 0)),
            label=str(data.get("label", "page")),
            headings=[str(item) for item in data.get("headings", [])],
            raw_tokens=int(data.get("raw_tokens", 0)),
            clean_tokens=int(data.get("clean_tokens", 0)),
            warnings=[str(item) for item in data.get("warnings", [])],
        )

    def to_dict(self) -> dict:
        return {
            "hash": self.hash,
            "size": self.size,
            "mtime": self.mtime,
            "output": self.output,
            "pages": self.pages,
            "label": self.label,
            "headings": self.headings,
            "raw_tokens": self.raw_tokens,
            "clean_tokens": self.clean_tokens,
            "warnings": self.warnings,
        }


@dataclass
class Cache:
    root: Path
    config: dict
    entries: dict[str, CacheEntry] = field(default_factory=dict)
    last_run: dict = field(default_factory=dict)
    config_matches: bool = True
    warnings: list[str] = field(default_factory=list)

    def get(self, rel: str, digest: str, output: str) -> CacheEntry | None:
        if not self.config_matches:
            return None
        entry = self.entries.get(rel)
        if entry is None:
            return None
        if entry.hash != digest or entry.output != output:
            return None
        output_path = self.root / entry.output
        if not output_path.exists():
            return None
        return entry


def load_cache(root: Path, config: dict) -> Cache:
    path = cache_path(root)
    if not path.exists():
        return Cache(root=root.resolve(), config=config)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return Cache(
            root=root.resolve(),
            config=config,
            warnings=[f"cache unreadable ({exc}); starting fresh"],
        )

    entries: dict[str, CacheEntry] = {}
    for rel, raw in (data.get("entries") or {}).items():
        try:
            entries[str(rel)] = CacheEntry.from_dict(raw)
        except (KeyError, TypeError, ValueError):
            continue

    stored_config = data.get("config") or {}
    return Cache(
        root=root.resolve(),
        config=config,
        entries=entries,
        last_run=data.get("last_run") or {},
        config_matches=stored_config == config,
    )


def save_cache(cache: Cache) -> None:
    directory = cache_dir(cache.root)
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": CACHE_VERSION,
        "config": cache.config,
        "last_run": cache.last_run,
        "entries": {
            rel: entry.to_dict() for rel, entry in sorted(cache.entries.items())
        },
    }

    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp"
    )
    try:
        with handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(handle.name, cache_path(cache.root))
    except Exception:
        Path(handle.name).unlink(missing_ok=True)
        raise


def delete_owned_output(root: Path, rel_output: str) -> None:
    """Delete a converted file only when it lives inside ``.doc2md``."""
    doc_dir = cache_dir(root)
    target = (root / rel_output).resolve()
    if doc_dir in target.parents and target.is_file():
        target.unlink()
