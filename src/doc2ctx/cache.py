"""Content-hash cache stored in ``<project>/.doc2ctx/cache.json``."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

CACHE_DIR = ".doc2ctx"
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


def _list_field(data: dict, key: str) -> list:
    value = data.get(key) or []
    return value if isinstance(value, list) else []


def cache_path(root: Path) -> Path:
    return cache_dir(root) / CACHE_FILE


def cache_config(
    model: str,
    pdf_engine: str,
    split: bool = False,
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
) -> dict:
    lang = str(ocr_lang).strip()
    engine = str(ocr_engine).strip().lower() or "auto"
    if not ocr:
        lang = "eng"
        engine = "auto"
    elif engine == "auto":
        engine = "tesseract" if shutil.which("tesseract") else "rapidocr"
    return {
        "doc2ctx": __version__,
        "model": model,
        "pdf_engine": pdf_engine,
        "split": split,
        "ocr": bool(ocr),
        "ocr_lang": lang,
        "ocr_engine": engine,
    }


@dataclass
class CachePart:
    output: str
    title: str
    tokens: int = 0
    pages: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> "CachePart":
        return cls(
            output=str(data["output"]),
            title=str(data.get("title", "")),
            tokens=int(data.get("tokens", 0)),
            pages=int(data.get("pages", 0)),
        )

    def to_dict(self) -> dict:
        return {
            "output": self.output,
            "title": self.title,
            "tokens": self.tokens,
            "pages": self.pages,
        }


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
    split: bool = False
    parts: list[CachePart] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "CacheEntry":
        parts = []
        for item in _list_field(data, "parts"):
            try:
                parts.append(CachePart.from_dict(item))
            except (KeyError, TypeError, ValueError):
                continue
        return cls(
            hash=str(data["hash"]),
            size=int(data.get("size", 0)),
            mtime=float(data.get("mtime", 0.0)),
            output=str(data["output"]),
            pages=int(data.get("pages", 0)),
            label=str(data.get("label", "page")),
            headings=[str(item) for item in _list_field(data, "headings")],
            raw_tokens=int(data.get("raw_tokens", 0)),
            clean_tokens=int(data.get("clean_tokens", 0)),
            warnings=[str(item) for item in _list_field(data, "warnings")],
            split=bool(data.get("split", False)),
            parts=parts,
        )

    def to_dict(self) -> dict:
        data = {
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
            "split": self.split,
        }
        if self.parts:
            data["parts"] = [part.to_dict() for part in self.parts]
        return data


@dataclass
class Cache:
    root: Path
    config: dict
    stored_config: dict = field(default_factory=dict)
    entries: dict[str, CacheEntry] = field(default_factory=dict)
    last_run: dict = field(default_factory=dict)
    config_matches: bool = True
    warnings: list[str] = field(default_factory=list)

    def get(self, rel: str, digest: str, output: str) -> CacheEntry | None:
        if not self.config_matches:
            return None
        entry = self.entries.get(rel)
        if entry is None or entry.hash != digest:
            return None

        if entry.split:
            if not entry.parts:
                return None
            if not all((self.root / part.output).exists() for part in entry.parts):
                return None
            return entry

        if entry.output != output or not (self.root / entry.output).exists():
            return None
        return entry


def load_cache(root: Path, config: dict) -> Cache:
    path = cache_path(root)
    if not path.exists():
        return Cache(root=root.resolve(), config=config)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("cache root must be an object")
        raw_entries = data.get("entries", {})
        if raw_entries is None:
            raw_entries = {}
        if not isinstance(raw_entries, dict):
            raise ValueError("cache entries must be an object")
    except (OSError, ValueError) as exc:
        return Cache(
            root=root.resolve(),
            config=config,
            warnings=[f"cache unreadable ({exc}); starting fresh"],
        )

    entries: dict[str, CacheEntry] = {}
    for rel, raw in raw_entries.items():
        if not isinstance(raw, dict):
            continue
        try:
            entries[str(rel)] = CacheEntry.from_dict(raw)
        except (KeyError, TypeError, ValueError):
            continue

    stored_config = data.get("config")
    if not isinstance(stored_config, dict):
        stored_config = {}
    last_run = data.get("last_run")
    if not isinstance(last_run, dict):
        last_run = {}
    return Cache(
        root=root.resolve(),
        config=config,
        stored_config=stored_config,
        entries=entries,
        last_run=last_run,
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


def load_matching_cache(
    root: Path,
    model: str,
    pdf_engine: str,
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
) -> Cache:
    """Load the cache, preserving its stored split mode when possible."""
    cache = load_cache(
        root,
        cache_config(
            model, pdf_engine, ocr=ocr, ocr_lang=ocr_lang, ocr_engine=ocr_engine
        ),
    )
    if cache.stored_config.get("split"):
        return load_cache(
            root,
            cache_config(
                model,
                pdf_engine,
                split=True,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
            ),
        )
    return cache


def delete_owned_output(root: Path, rel_output: str) -> None:
    """Delete a converted file only when it lives inside ``.doc2ctx``."""
    doc_dir = cache_dir(root)
    target = (root / rel_output).resolve()
    if doc_dir in target.parents and target.is_file():
        target.unlink()
