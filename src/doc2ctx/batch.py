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
    CachePart,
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
from .progress import ProgressCallback
from .split import (
    COMBINED_MARKDOWN_MARKER,
    COMBINED_PLAIN_MARKER,
    combine_markdown,
)
from .tokens import DEFAULT_MODEL


def _entry_outputs_exist(root: Path, entry: CacheEntry) -> bool:
    outputs = [part.output for part in entry.parts] if entry.parts else [entry.output]
    return bool(outputs) and all((root / output).exists() for output in outputs)


def _delete_entry_outputs(root: Path, entry: CacheEntry | None) -> None:
    if entry is None:
        return
    outputs = [part.output for part in entry.parts] if entry.parts else [entry.output]
    for output in outputs:
        delete_owned_output(root, output)


def _is_generated_combined(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            lines = [handle.readline().strip() for _ in range(3)]
    except OSError:
        return False
    if lines[0] == "# Combined Course":
        return lines[1] == COMBINED_MARKDOWN_MARKER or lines[2].startswith(
            "<!-- source:"
        )
    if lines[0] == "Combined Course":
        return lines[2] == COMBINED_PLAIN_MARKER or lines[2].startswith("Source:")
    return False


def _write_combined(root: Path, entries: dict[str, CacheEntry]) -> Path | None:
    chunks: list[tuple[str, str]] = []
    for rel, entry in sorted(entries.items()):
        if entry.parts:
            texts = []
            for part in entry.parts:
                path = root / part.output
                if path.exists():
                    texts.append(path.read_text(encoding="utf-8"))
            text = "\n\n".join(texts)
        else:
            path = root / entry.output
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
        if text.strip():
            chunks.append((rel, text))

    if not chunks:
        return None
    destination = root / CACHE_DIR / "course.md"
    destination.write_text(combine_markdown(chunks), encoding="utf-8")
    return destination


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
    combined: Path | None = None

    @property
    def converted(self) -> int:
        return self.counts["converted"] + self.counts["new"] + self.counts["changed"]

    @property
    def failed(self) -> int:
        return self.counts["failed"]

    @property
    def cached(self) -> int:
        return self.counts["cached"]


def _report(
    progress: ProgressCallback | None,
    completed: int,
    total: int,
    label: str,
) -> None:
    if progress is not None:
        progress(completed, total, label)


def _path_key(path: Path | str) -> str:
    return Path(path).as_posix().casefold()


def _path_conflicts(path: Path | str, used: set[str]) -> bool:
    key = _path_key(path)
    return any(
        key == item or key.startswith(f"{item}/") or item.startswith(f"{key}/")
        for item in used
    )


def _unique_beside_output(source: Path, suffix: str, used: set[str]) -> Path:
    base = source.parent
    name = source.name
    while _path_conflicts(base / f"{name}{suffix}", used):
        if base.parent == base:
            break
        name = f"{base.name}__{name}"
        base = base.parent
    output = base / f"{name}{suffix}"
    counter = 2
    while _path_conflicts(output, used):
        output = base / f"{name}-{counter}{suffix}"
        counter += 1
    return output


def plan_outputs_beside(
    files: list[Path],
    as_text: bool = False,
    reserved: set[Path] | None = None,
) -> dict[Path, Path]:
    """Map each source to a unique output next to it."""
    suffix = ".txt" if as_text else ".md"
    used = {_path_key(path) for path in reserved or ()}
    initial = {source: source.with_suffix(suffix) for source in files}
    counts = Counter(_path_key(output) for output in initial.values())
    mapping: dict[Path, Path] = {}
    for source in files:
        output = initial[source]
        if counts[_path_key(output)] > 1 or _path_conflicts(output, used):
            output = _unique_beside_output(source, suffix, used)
        mapping[source] = output
        used.add(_path_key(output))
    return mapping


def plan_outputs(
    root: Path, files: list[Path], reserved: set[Path | str] | None = None
) -> dict[Path, str]:
    """Map each source to a unique output path under ``.doc2ctx``."""
    initial: dict[Path, Path] = {}
    for source in files:
        rel = source.relative_to(root)
        initial[source] = Path(CACHE_DIR) / rel.with_suffix(".md")

    counts = Counter(_path_key(output) for output in initial.values())
    used = {_path_key(path) for path in reserved or ()}
    mapping: dict[Path, str] = {}
    for source in files:
        rel = source.relative_to(root)
        output = initial[source]
        if counts[_path_key(output)] > 1 or _path_conflicts(output, used):
            output = Path(CACHE_DIR) / rel.parent / f"{rel.name}.md"
        if _path_conflicts(output, used):
            flat = rel.as_posix().replace("/", "__")
            output = Path(CACHE_DIR) / f"{flat}.md"
        counter = 2
        while _path_conflicts(output, used):
            output = Path(CACHE_DIR) / f"{flat}-{counter}.md"
            counter += 1
        mapping[source] = output.as_posix()
        used.add(_path_key(output))
    return mapping


def convert_folder(
    root: Path,
    *,
    as_text: bool = False,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
    split: bool = False,
    combine: bool = False,
    force: bool = False,
    progress: ProgressCallback | None = None,
) -> BatchReport:
    """Convert every supported file, writing output beside each source."""
    root = root.resolve()
    report = BatchReport(root=root)
    files = iter_documents(root)
    combined_destination = (
        root / ("course.txt" if as_text else "course.md") if combine else None
    )
    outputs = plan_outputs_beside(
        files,
        as_text=as_text,
        reserved={combined_destination} if combined_destination else None,
    )
    combined_chunks: list[tuple[str, str]] = []
    total = len(files) + (1 if combine else 0)
    _report(progress, 0, total, "starting")

    for index, source in enumerate(files, start=1):
        rel = source.relative_to(root).as_posix()
        try:
            result = convert_file(
                source,
                as_text=as_text,
                pdf_engine=pdf_engine,
                model=model,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
                output=outputs[source],
                split=split,
                force=force,
            )
        except ConversionError as exc:
            report.counts["failed"] += 1
            message = f"{source.relative_to(root)}: {exc}"
            report.warnings.append(message)
            report.items.append(BatchItem(source, "failed", message=str(exc)))
            _report(progress, index, total, f"failed {rel}")
            continue

        if not result.markdown.strip():
            report.counts["empty"] += 1
            report.warnings.append(f"{source.relative_to(root)}: no text extracted")
            report.items.append(
                BatchItem(source, "empty", result.output, message="no text extracted")
            )
            _report(progress, index, total, f"empty {rel}")
            continue

        report.counts["converted"] += 1
        report.items.append(
            BatchItem(source, "converted", result.output, result=result)
        )
        combined_chunks.append((rel, result.markdown))
        _report(progress, index, total, f"converted {rel}")

    if combine and combined_destination is not None:
        _report(progress, len(files), total, "combining")
        if report.failed and not force:
            report.warnings.append(
                f"{combined_destination.name}: combine skipped after conversion "
                "failures; use --force to overwrite"
            )
        elif combined_chunks:
            if combined_destination.exists() and not force:
                report.counts["failed"] += 1
                report.warnings.append(
                    f"{combined_destination.name}: output exists; "
                    "use --force to overwrite"
                )
            else:
                combined_destination.write_text(
                    combine_markdown(combined_chunks, plain=as_text), encoding="utf-8"
                )
                report.combined = combined_destination
        elif not report.failed and combined_destination.exists():
            if force or _is_generated_combined(combined_destination):
                combined_destination.unlink()
            else:
                report.warnings.append(
                    f"{combined_destination.name}: kept existing file; "
                    "use --force to remove"
                )

    _report(progress, total, total, "done")
    return report


def sync_folder(
    root: Path,
    *,
    pdf_engine: str = "auto",
    model: str = DEFAULT_MODEL,
    ocr: bool = False,
    ocr_lang: str = "eng",
    ocr_engine: str = "auto",
    split: bool = False,
    combine: bool = False,
    progress: ProgressCallback | None = None,
) -> BatchReport:
    """Convert new/changed files into ``.doc2ctx`` and refresh the index."""
    root = root.resolve()
    cache_dir(root).mkdir(parents=True, exist_ok=True)

    config = cache_config(
        model,
        pdf_engine,
        split=split,
        ocr=ocr,
        ocr_lang=ocr_lang,
        ocr_engine=ocr_engine,
    )
    cache = load_cache(root, config)
    report = BatchReport(root=root, warnings=list(cache.warnings))

    files = iter_documents(root)
    outputs = plan_outputs(
        root,
        files,
        reserved={Path(CACHE_DIR) / "INDEX.md", Path(CACHE_DIR) / "course.md"},
    )
    entries: dict[str, CacheEntry] = {}
    current = {source.relative_to(root).as_posix() for source in files}
    total = len(files) + 2 + (1 if combine else 0)
    _report(progress, 0, total, "starting")

    for rel, entry in cache.entries.items():
        if rel in current:
            continue
        _delete_entry_outputs(root, entry)
        report.counts["removed"] += 1
        report.items.append(BatchItem(root / rel, "removed", root / entry.output))
    if report.counts["removed"]:
        _report(progress, 0, total, "removed stale outputs")

    for index, source in enumerate(files, start=1):
        rel = source.relative_to(root).as_posix()
        output_rel = outputs[source]
        output_path = root / output_rel
        digest = hash_file(source)
        previous = cache.entries.get(rel)

        hit = cache.get(rel, digest, output_rel)
        if hit is not None:
            stat = source.stat()
            hit.size = stat.st_size
            hit.mtime = stat.st_mtime
            entries[rel] = hit
            report.counts["cached"] += 1
            report.items.append(BatchItem(source, "cached", output_path))
            _report(progress, index, total, f"cached {rel}")
            continue

        try:
            result = convert_file(
                source,
                output=output_path,
                pdf_engine=pdf_engine,
                model=model,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
                split=split,
                force=True,
            )
        except ConversionError as exc:
            report.counts["failed"] += 1
            report.warnings.append(f"{rel}: {exc}")
            report.items.append(
                BatchItem(source, "failed", output_path, message=str(exc))
            )
            if previous is not None:
                if cache.config_matches and _entry_outputs_exist(root, previous):
                    entries[rel] = previous
                else:
                    _delete_entry_outputs(root, previous)
            _report(progress, index, total, f"failed {rel}")
            continue

        if not result.markdown.strip():
            report.counts["failed"] += 1
            report.warnings.append(f"{rel}: no text extracted")
            report.items.append(
                BatchItem(source, "failed", output_path, message="no text extracted")
            )
            _delete_entry_outputs(root, previous)
            _report(progress, index, total, f"failed {rel}")
            continue

        if result.parts:
            new_outputs = {
                part.output.relative_to(root).as_posix() for part in result.parts
            }
            entry_output = next(iter(sorted(new_outputs)))
        else:
            if not output_path.exists():
                report.counts["failed"] += 1
                report.warnings.append(f"{rel}: no output written")
                report.items.append(
                    BatchItem(
                        source, "failed", output_path, message="no output written"
                    )
                )
                _report(progress, index, total, f"failed {rel}")
                continue
            new_outputs = {output_rel}
            entry_output = output_rel

        if previous is not None:
            old_outputs = (
                {part.output for part in previous.parts}
                if previous.parts
                else {previous.output}
            )
            for stale in old_outputs - new_outputs:
                delete_owned_output(root, stale)

        stat = source.stat()
        entry = CacheEntry(
            hash=digest,
            size=stat.st_size,
            mtime=stat.st_mtime,
            output=entry_output,
            pages=result.page_count,
            label=result.extraction.label,
            headings=top_headings(result.markdown),
            raw_tokens=result.raw_tokens,
            clean_tokens=result.clean_tokens,
            warnings=list(result.warnings),
            split=bool(result.parts),
            parts=[
                CachePart(
                    output=part.output.relative_to(root).as_posix(),
                    title=part.title,
                    tokens=part.tokens,
                    pages=part.pages,
                )
                for part in result.parts
            ],
        )
        entries[rel] = entry
        status = "changed" if previous is not None else "new"
        report.counts[status] += 1
        report.items.append(BatchItem(source, status, output_path, result=result))
        _report(progress, index, total, f"{status} {rel}")

    _report(progress, len(files), total, "saving cache")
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
    if combine:
        _report(progress, len(files) + 1, total, "combining")
        course = root / CACHE_DIR / "course.md"
        if report.failed:
            report.warnings.append(
                "course.md: combine skipped after conversion failures"
            )
        elif course.exists() and not _is_generated_combined(course):
            report.warnings.append("course.md: kept existing file")
        else:
            report.combined = _write_combined(root, entries)
            if report.combined is None:
                course.unlink(missing_ok=True)
        _report(progress, len(files) + 2, total, "combined")
    else:
        _report(progress, len(files) + 1, total, "cache saved")
    _report(progress, total - 1, total, "writing index")
    rebuild_index(root, cache)
    _report(progress, total, total, "done")
    report.cache = cache
    return report
