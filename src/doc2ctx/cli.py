"""Command line interface."""

from __future__ import annotations

from pathlib import Path

import typer

from .batch import BatchReport, convert_folder, sync_folder
from .cache import CacheEntry, load_matching_cache
from .discovery import iter_documents
from .extractors.pdf import OCR_ENGINES
from .init import update_instructions
from .model import ConversionError
from .pipeline import analyze_file, convert_file
from .progress import LiveProgress, ProgressBar, progress_enabled
from .tokens import DEFAULT_MODEL, savings
from .update import prepare_update

app = typer.Typer(
    add_completion=False,
    help="Convert PDF, PPTX and DOCX into clean Markdown context for AI agents.",
    no_args_is_help=True,
)


@app.callback()
def main(
    no_update: bool = typer.Option(
        False, "--no-update", help="Disable automatic update checks."
    ),
) -> None:
    """Convert documents into clean, token-efficient Markdown context."""
    try:
        notice = prepare_update(disabled=no_update)
    except Exception:
        notice = None
    if notice:
        typer.echo(notice, err=True)


def _validate_ocr_options(
    ocr: bool, pdf_engine: str, ocr_lang: str, ocr_engine: str
) -> str:
    ocr_engine = ocr_engine.strip().lower()
    if not ocr:
        return ocr_engine
    if pdf_engine == "markitdown":
        typer.echo("error: OCR requires the pymupdf4llm PDF engine", err=True)
        raise typer.Exit(1)
    if not ocr_lang.strip():
        typer.echo("error: OCR language must not be empty", err=True)
        raise typer.Exit(1)
    if ocr_engine not in OCR_ENGINES:
        typer.echo(
            f"error: unknown OCR engine: {ocr_engine} "
            "(use auto, tesseract or rapidocr)",
            err=True,
        )
        raise typer.Exit(1)
    return ocr_engine


def _live_progress(no_progress: bool, label: str) -> LiveProgress:
    return LiveProgress(
        enabled=progress_enabled(disabled=no_progress),
        label=label,
    )


def _format_tokens(value: int) -> str:
    return f"~{value:,}"


def _format_delta(raw: int, clean: int) -> str:
    return f"{_format_tokens(raw)} -> {_format_tokens(clean)} tokens"


def _print_totals(raw: int, clean: int) -> None:
    saved_tokens = raw - clean
    saved_percent = savings(raw, clean)
    typer.echo(f"Raw extracted text:  {_format_tokens(raw)} tokens")
    typer.echo(f"Clean Markdown:      {_format_tokens(clean)} tokens")
    typer.echo(
        f"Saved:               {_format_tokens(saved_tokens)} tokens "
        f"({saved_percent:.0f}%)"
    )
    typer.echo(
        "Note: counts are approximate. Native upload cost varies by AI provider."
    )


def _print_batch(report: BatchReport) -> None:
    for item in report.items:
        try:
            label = item.source.relative_to(report.root).as_posix()
        except ValueError:
            label = str(item.source)
        detail = f" ({item.message})" if item.message else ""
        if item.result and item.result.parts:
            detail += f" [{len(item.result.parts)} parts]"
        typer.echo(f"  {label}: {item.status}{detail}")
    for warning in report.warnings:
        typer.echo(f"  warning: {warning}")


@app.command()
def convert(
    path: Path = typer.Argument(..., help="File or folder to convert."),
    text: bool = typer.Option(False, "--text", help="Write plain .txt instead of .md."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    ocr: bool = typer.Option(
        False, "--ocr", help="OCR scanned PDF pages (Tesseract or RapidOCR)."
    ),
    ocr_lang: str = typer.Option(
        "eng",
        "--ocr-lang",
        help="OCR language(s), default eng; Tesseract accepts eng+ben, RapidOCR one language.",
    ),
    ocr_engine: str = typer.Option(
        "auto",
        "--ocr-engine",
        help="OCR engine: auto (Tesseract if installed, else RapidOCR), tesseract or rapidocr.",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    split: bool = typer.Option(
        False, "--split", help="Split output by top-level headings."
    ),
    combine: bool = typer.Option(
        False,
        "--combine",
        help="Also merge folder output into course.md or course.txt.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Overwrite existing output files."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show warnings and details."),
    no_progress: bool = typer.Option(
        False, "--no-progress", help="Disable the live progress bar."
    ),
) -> None:
    """Convert a document, or every document in a folder."""
    if not path.exists():
        typer.echo(f"error: no such file or folder: {path}", err=True)
        raise typer.Exit(1)
    if path.is_file() and combine:
        typer.echo("error: --combine needs a folder", err=True)
        raise typer.Exit(1)
    ocr_engine = _validate_ocr_options(ocr, pdf_engine, ocr_lang, ocr_engine)

    if path.is_dir():
        progress = _live_progress(no_progress, "convert")
        try:
            report = convert_folder(
                path,
                as_text=text,
                pdf_engine=pdf_engine,
                model=model,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
                split=split,
                combine=combine,
                force=force,
                progress=progress,
            )
        finally:
            progress.close()
        empty = report.counts["empty"]
        extra = f", combined {report.combined.name}" if report.combined else ""
        typer.echo(
            f"convert: {report.converted} converted, {empty} empty, "
            f"{report.failed} failed -> next to sources{extra}"
        )
        if verbose:
            _print_batch(report)
        elif report.warnings:
            for warning in report.warnings:
                typer.echo(f"  warning: {warning}", err=True)
        if report.failed:
            raise typer.Exit(1)
        return

    bar = ProgressBar(
        100,
        label=path.name,
        enabled=progress_enabled(disabled=no_progress),
    )
    bar.start()
    try:
        try:
            result = convert_file(
                path,
                as_text=text,
                pdf_engine=pdf_engine,
                model=model,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
                split=split,
                force=force,
                on_stage=bar.update,
            )
        except ConversionError as exc:
            bar.abort("failed")
            typer.echo(f"warning: skipped {path.name}: {exc}", err=True)
            raise typer.Exit(1) from exc
        except BaseException:
            bar.abort("failed")
            raise
        bar.finish("done")
    finally:
        bar.close()

    saved = savings(result.raw_tokens, result.clean_tokens)
    target = f"{len(result.parts)} parts" if result.parts else result.output.name
    typer.echo(
        f"{path.name} -> {target} "
        f"({result.page_count} {result.extraction.label}s, "
        f"{_format_delta(result.raw_tokens, result.clean_tokens)}, "
        f"{saved:.0f}% saved)"
    )
    if verbose:
        typer.echo(
            f"  cleaned: removed {result.stats.removed_pages} pages, "
            f"{result.stats.removed_lines} lines"
        )
        for warning in result.warnings:
            typer.echo(f"  warning: {warning}")
        typer.echo("  token counts are approximate; other models tokenize differently")


@app.command()
def sync(
    root: Path = typer.Argument(..., help="Project folder to sync."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    ocr: bool = typer.Option(
        False, "--ocr", help="OCR scanned PDF pages (Tesseract or RapidOCR)."
    ),
    ocr_lang: str = typer.Option(
        "eng",
        "--ocr-lang",
        help="OCR language(s), default eng; Tesseract accepts eng+ben, RapidOCR one language.",
    ),
    ocr_engine: str = typer.Option(
        "auto",
        "--ocr-engine",
        help="OCR engine: auto (Tesseract if installed, else RapidOCR), tesseract or rapidocr.",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    split: bool = typer.Option(
        False, "--split", help="Split output by top-level headings."
    ),
    combine: bool = typer.Option(
        False, "--combine", help="Merge all converted files into .doc2ctx/course.md."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show per-file details."),
    no_progress: bool = typer.Option(
        False, "--no-progress", help="Disable the live progress bar."
    ),
) -> None:
    """Convert new/changed files into .doc2ctx and refresh INDEX.md."""
    if not root.is_dir():
        typer.echo(f"error: not a folder: {root}", err=True)
        raise typer.Exit(1)
    ocr_engine = _validate_ocr_options(ocr, pdf_engine, ocr_lang, ocr_engine)

    progress = _live_progress(no_progress, "sync")
    try:
        report = sync_folder(
            root,
            pdf_engine=pdf_engine,
            model=model,
            ocr=ocr,
            ocr_lang=ocr_lang,
            ocr_engine=ocr_engine,
            split=split,
            combine=combine,
            progress=progress,
        )
    finally:
        progress.close()
    extra = f", combined {report.combined.name}" if report.combined else ""
    typer.echo(
        f"sync: {report.converted} converted, {report.cached} cached, "
        f"{report.counts['removed']} removed, {report.failed} failed -> .doc2ctx/{extra}"
    )
    if verbose:
        _print_batch(report)
    elif report.warnings:
        for warning in report.warnings:
            typer.echo(f"  warning: {warning}", err=True)
    if report.failed:
        raise typer.Exit(1)


@app.command()
def init(
    root: Path = typer.Argument(..., help="Project folder to initialise."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    ocr: bool = typer.Option(
        False, "--ocr", help="OCR scanned PDF pages (Tesseract or RapidOCR)."
    ),
    ocr_lang: str = typer.Option(
        "eng",
        "--ocr-lang",
        help="OCR language(s), default eng; Tesseract accepts eng+ben, RapidOCR one language.",
    ),
    ocr_engine: str = typer.Option(
        "auto",
        "--ocr-engine",
        help="OCR engine: auto (Tesseract if installed, else RapidOCR), tesseract or rapidocr.",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    split: bool | None = typer.Option(
        None,
        "--split/--no-split",
        help="Split output; defaults to the mode already used by the cache.",
    ),
    combine: bool = typer.Option(
        False, "--combine", help="Merge all converted files into .doc2ctx/course.md."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show per-file details."),
    no_progress: bool = typer.Option(
        False, "--no-progress", help="Disable the live progress bar."
    ),
) -> None:
    """Sync the folder, then add instructions to AGENTS.md and CLAUDE.md."""
    if not root.is_dir():
        typer.echo(f"error: not a folder: {root}", err=True)
        raise typer.Exit(1)
    ocr_engine = _validate_ocr_options(ocr, pdf_engine, ocr_lang, ocr_engine)

    split_mode = split
    if split_mode is None:
        existing = load_matching_cache(
            root.resolve(),
            model,
            pdf_engine,
            ocr=ocr,
            ocr_lang=ocr_lang,
            ocr_engine=ocr_engine,
        )
        split_mode = bool(existing.config.get("split")) if existing.entries else False

    progress = _live_progress(no_progress, "init")
    try:
        report = sync_folder(
            root,
            pdf_engine=pdf_engine,
            model=model,
            ocr=ocr,
            ocr_lang=ocr_lang,
            ocr_engine=ocr_engine,
            split=split_mode,
            combine=combine,
            progress=progress,
        )
    finally:
        progress.close()
    typer.echo(
        f"sync: {report.converted} converted, {report.cached} cached, "
        f"{report.counts['removed']} removed, {report.failed} failed -> .doc2ctx/"
    )
    if verbose:
        _print_batch(report)
    elif report.warnings:
        for warning in report.warnings:
            typer.echo(f"  warning: {warning}", err=True)

    results = update_instructions(root)
    details = ", ".join(f"{name} ({action})" for name, action in results.items())
    typer.echo(f"init: {details}")
    if report.failed:
        raise typer.Exit(1)


@app.command()
def summary(
    paths: list[Path] = typer.Argument(..., help="Files or one project folder."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    ocr: bool = typer.Option(
        False, "--ocr", help="OCR scanned PDF pages (Tesseract or RapidOCR)."
    ),
    ocr_lang: str = typer.Option(
        "eng",
        "--ocr-lang",
        help="OCR language(s), default eng; Tesseract accepts eng+ben, RapidOCR one language.",
    ),
    ocr_engine: str = typer.Option(
        "auto",
        "--ocr-engine",
        help="OCR engine: auto (Tesseract if installed, else RapidOCR), tesseract or rapidocr.",
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show per-file details."),
    no_progress: bool = typer.Option(
        False, "--no-progress", help="Disable the live progress bar."
    ),
) -> None:
    """Report raw versus clean token counts."""
    ocr_engine = _validate_ocr_options(ocr, pdf_engine, ocr_lang, ocr_engine)
    if len(paths) == 1 and paths[0].is_dir():
        progress = _live_progress(no_progress, "summary")
        try:
            _summary_folder(
                paths[0],
                pdf_engine=pdf_engine,
                model=model,
                ocr=ocr,
                ocr_lang=ocr_lang,
                ocr_engine=ocr_engine,
                verbose=verbose,
                progress=progress,
            )
        finally:
            progress.close()
        return

    results = []
    warnings: list[str] = []
    total = len(paths)
    progress = _live_progress(no_progress, "summary")
    progress(0, total, "starting")
    try:
        for index, path in enumerate(paths, start=1):
            if not path.is_file():
                warnings.append(f"warning: skipped {path}: not a file")
                progress(index, total, f"skipped {path.name}")
                continue
            try:
                results.append(
                    analyze_file(
                        path,
                        pdf_engine=pdf_engine,
                        model=model,
                        ocr=ocr,
                        ocr_lang=ocr_lang,
                        ocr_engine=ocr_engine,
                    )
                )
            except ConversionError as exc:
                warnings.append(f"warning: skipped {path.name}: {exc}")
                progress(index, total, f"failed {path.name}")
            else:
                progress(index, total, f"analyzed {path.name}")
    finally:
        progress.close()
    for warning in warnings:
        typer.echo(warning, err=True)

    if not results:
        typer.echo("error: nothing to summarize", err=True)
        raise typer.Exit(1)

    for result in results:
        percent = savings(result.raw_tokens, result.clean_tokens)
        typer.echo(
            f"  {result.source.name}: "
            f"{_format_delta(result.raw_tokens, result.clean_tokens)} "
            f"({percent:.0f}%)"
        )
        if verbose:
            typer.echo(
                f"    cleaned: removed {result.stats.removed_pages} pages, "
                f"{result.stats.removed_lines} lines"
            )
            for warning in result.warnings:
                typer.echo(f"    warning: {warning}")

    typer.echo(f"Files analyzed: {len(results)}")
    _print_totals(
        sum(result.raw_tokens for result in results),
        sum(result.clean_tokens for result in results),
    )


def _cache_sources_current(root: Path, entries: dict[str, CacheEntry]) -> bool:
    documents = {path.relative_to(root).as_posix() for path in iter_documents(root)}
    if documents != set(entries):
        return False
    for rel, entry in entries.items():
        try:
            stat = (root / rel).stat()
        except OSError:
            return False
        if stat.st_size != entry.size:
            return False
        if abs(stat.st_mtime - entry.mtime) > 1e-6:
            return False
        outputs = (
            [part.output for part in entry.parts] if entry.parts else [entry.output]
        )
        if not all((root / output).exists() for output in outputs):
            return False
    return True


def _summary_folder(
    root: Path,
    *,
    pdf_engine: str,
    model: str,
    ocr: bool,
    ocr_lang: str,
    ocr_engine: str,
    verbose: bool,
    progress: LiveProgress | None = None,
) -> None:
    root = root.resolve()
    cache = load_matching_cache(
        root,
        model,
        pdf_engine,
        ocr=ocr,
        ocr_lang=ocr_lang,
        ocr_engine=ocr_engine,
    )

    if (
        cache.entries
        and cache.config_matches
        and _cache_sources_current(root, cache.entries)
    ):
        if verbose:
            for rel, entry in sorted(cache.entries.items()):
                typer.echo(
                    f"  {rel}: "
                    f"{_format_delta(entry.raw_tokens, entry.clean_tokens)} "
                    f"({savings(entry.raw_tokens, entry.clean_tokens):.0f}%)"
                )
        last = cache.last_run
        typer.echo(
            f"Files in cache: {len(cache.entries)} "
            f"(last sync cached: {last.get('cached', 0)})"
        )
        _print_totals(
            sum(entry.raw_tokens for entry in cache.entries.values()),
            sum(entry.clean_tokens for entry in cache.entries.values()),
        )
        return

    if cache.entries:
        reason = "stale" if cache.config_matches else "settings changed"
        typer.echo(f"note: cache is {reason}; analyzing current files", err=True)

    documents = list(iter_documents(root))
    total = len(documents)
    if progress is not None:
        progress(0, total, "starting")
    results = []
    warnings: list[str] = []
    for index, path in enumerate(documents, start=1):
        rel = path.relative_to(root).as_posix()
        try:
            results.append(
                analyze_file(
                    path,
                    pdf_engine=pdf_engine,
                    model=model,
                    ocr=ocr,
                    ocr_lang=ocr_lang,
                    ocr_engine=ocr_engine,
                )
            )
        except ConversionError as exc:
            warnings.append(f"warning: skipped {rel}: {exc}")
            if progress is not None:
                progress(index, total, f"failed {rel}")
        else:
            if progress is not None:
                progress(index, total, f"analyzed {rel}")
    if progress is not None:
        progress(total, total, "done")
        progress.close()
    for warning in warnings:
        typer.echo(warning, err=True)

    if not results:
        typer.echo("error: no documents found", err=True)
        raise typer.Exit(1)

    if verbose:
        for result in results:
            typer.echo(
                f"  {result.source.relative_to(root)}: "
                f"{_format_delta(result.raw_tokens, result.clean_tokens)} "
                f"({savings(result.raw_tokens, result.clean_tokens):.0f}%)"
            )
    suffix = "" if cache.entries else " (no cache; run `doc2ctx sync .`)"
    typer.echo(f"Files analyzed: {len(results)}{suffix}")
    _print_totals(
        sum(result.raw_tokens for result in results),
        sum(result.clean_tokens for result in results),
    )
