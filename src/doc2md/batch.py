"""Folder conversion and project sync."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .cache import (
    CACHE_DIR,
    Cache,
    CacheEntry,
    cache_config,
    cache_dir,
    delete_owned_output,
    hash_file,
    load_cache,
    save_cache,
)
from .discovery import iter_documents
from .index import rebuild_index, top_headings
from .model import ConversionError
from .pipeline import ConversionResult, convert_file
from .tokens import DEFAULT_MODEL


@dataclass
class BatchItem:
    source: Path
    status: str
    output: Path | None = None
    message: str = ""
    result: ConversionResult | None = None


@dataclass
class BatchReport:
    root: Path
    items: list[BatchItem] = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    warnings: list[str] = field(default_factory=list)
    cache: Cache | None = None

    @property
    def converted(self) -> int:
        return self.counts["converted"] + self.counts["new"] + self.counts["changed"]

    @property
    def failed(self) -> int:
        return self.counts["failed"]

    @property
    def cached(self) -> int:
        return self.counts["cached"]


def plan_outputs_beside(
    files: list[Path], as_text: bool = False
) -> dict[Path, Path]:
    """Map each source to a unique output next to it."""
    suffix = ".txt" if as_text else ".md"
    mapping = {source: source.with_suffix(suffix) for source in files}
    counts = Counter(mapping.values())
    for source, output in list(mapping.items()):
        if counts[output] > 1:
            mapping[source] = source.parent / f"{source.name}{suffix}"
    return mapping


def plan_outputs(root: Path, files: list[Path]) -> dict[Path, str]:
    """Map each source to a unique output path under ``.doc2md``."""
    mapping: dict[Path, str] = {}
    for source in files:
        rel = source.relative_to(root)
        mapping[source] = (Path(CACHE_DIR) / rel.with_suffix(".md")).as_posix()

    counts = Counter(mapping.values())
    for source, output in list(mapping.items()):
        if counts[output] > 1:
            rel = source.relative_to(root)
            mapping[source] = (
                Path(CACHE_DIR) / rel.parent / f"{rel.name}.md"
            ).as_posix()
    return mapping


def convert_folder(
    root: Path,
    *,
    as_text: bool = False,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
) -> BatchReport:
    """Convert every supported file, writing output beside each source."""
    root = root.resolve()
    report = BatchReport(root=root)
    files = iter_documents(root)
    outputs = plan_outputs_beside(files, as_text=as_text)

    for source in files:
        try:
            result = convert_file(
                source,
                as_text=as_text,
                pdf_engine=pdf_engine,
                model=model,
                output=outputs[source],
            )
        except ConversionError as exc:
            report.counts["failed"] += 1
            message = f"{source.relative_to(root)}: {exc}"
            report.warnings.append(message)
            report.items.append(
                BatchItem(source, "failed", message=str(exc))
            )
            continue

        if not result.markdown.strip():
            report.counts["empty"] += 1
            report.warnings.append(f"{source.relative_to(root)}: no text extracted")
            report.items.append(
                BatchItem(source, "empty", result.output, message="no text extracted")
            )
            continue

        report.counts["converted"] += 1
        report.items.append(BatchItem(source, "converted", result.output, result=result))

    return report


def sync_folder(
    root: Path,
    *,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
) -> BatchReport:
    """Convert new/changed files into ``.doc2md`` and refresh the index."""
    root = root.resolve()
    cache_dir(root).mkdir(parents=True, exist_ok=True)

    config = cache_config(model, pdf_engine)
    cache = load_cache(root, config)
    report = BatchReport(root=root, warnings=list(cache.warnings))

    files = iter_documents(root)
    outputs = plan_outputs(root, files)
    entries: dict[str, CacheEntry] = {}
    current: set[str] = set()

    for source in files:
        rel = source.relative_to(root).as_posix()
        current.add(rel)
        output_rel = outputs[source]
        output_path = root / output_rel
        digest = hash_file(source)
        previous = cache.entries.get(rel)

        hit = cache.get(rel, digest, output_rel)
        if hit is not None:
            entries[rel] = hit
            report.counts["cached"] += 1
            report.items.append(BatchItem(source, "cached", output_path))
            continue

        try:
            result = convert_file(
                source,
                output=output_path,
                pdf_engine=pdf_engine,
                model=model,
            )
        except ConversionError as exc:
            report.counts["failed"] += 1
            report.warnings.append(f"{rel}: {exc}")
            report.items.append(
                BatchItem(source, "failed", output_path, message=str(exc))
            )
            if previous is not None and output_path.exists():
                entries[rel] = previous
            continue

        if not result.markdown.strip() or not output_path.exists():
            report.counts["failed"] += 1
            report.warnings.append(f"{rel}: no text extracted")
            report.items.append(
                BatchItem(source, "failed", output_path, message="no text extracted")
            )
            output_path.unlink(missing_ok=True)
            continue

        stat = source.stat()
        entry = CacheEntry(
            hash=digest,
            size=stat.st_size,
            mtime=stat.st_mtime,
            output=output_rel,
            pages=result.page_count,
            label=result.extraction.label,
            headings=top_headings(result.markdown),
            raw_tokens=result.raw_tokens,
            clean_tokens=result.clean_tokens,
            warnings=list(result.warnings),
        )
        entries[rel] = entry
        status = "changed" if previous is not None else "new"
        report.counts[status] += 1
        report.items.append(BatchItem(source, status, output_path, result=result))

    for rel, entry in cache.entries.items():
        if rel in current:
            continue
        delete_owned_output(root, entry.output)
        report.counts["removed"] += 1
        report.items.append(BatchItem(root / rel, "removed", root / entry.output))

    cache.entries = entries
    cache.config = config
    cache.config_matches = True
    cache.last_run = {
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "converted": report.counts["new"] + report.counts["changed"],
        "new": report.counts["new"],
        "changed": report.counts["changed"],
        "cached": report.counts["cached"],
        "removed": report.counts["removed"],
        "failed": report.counts["failed"],
    }
    save_cache(cache)
    rebuild_index(root, cache)
    report.cache = cache
    return report
