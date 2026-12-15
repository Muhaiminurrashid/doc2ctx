"""Command line interface."""

from __future__ import annotations

from pathlib import Path

import typer

from .batch import BatchReport, convert_folder, sync_folder
from .cache import cache_config, load_cache
from .discovery import iter_documents
from .model import ConversionError
from .pipeline import analyze_file, convert_file
from .tokens import DEFAULT_MODEL, savings

app = typer.Typer(
    add_completion=False,
    help="Convert PDF, PPTX and DOCX into clean Markdown for AI use.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Convert documents into clean, token-efficient Markdown."""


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
    typer.echo("Note: counts are approximate. Native upload cost varies by AI provider.")


def _print_batch(report: BatchReport) -> None:
    for item in report.items:
        try:
            label = item.source.relative_to(report.root).as_posix()
        except ValueError:
            label = str(item.source)
        detail = f" ({item.message})" if item.message else ""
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
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show warnings and details."),
) -> None:
    """Convert a document, or every document in a folder."""
    if not path.exists():
        typer.echo(f"error: no such file or folder: {path}", err=True)
        raise typer.Exit(1)

    if path.is_dir():
        report = convert_folder(
            path, as_text=text, pdf_engine=pdf_engine, model=model
        )
        empty = report.counts["empty"]
        typer.echo(
            f"convert: {report.converted} converted, {empty} empty, "
            f"{report.failed} failed -> next to sources"
        )
        if verbose:
            _print_batch(report)
        if report.failed and not report.converted:
            raise typer.Exit(1)
        return

    try:
        result = convert_file(path, as_text=text, pdf_engine=pdf_engine, model=model)
    except ConversionError as exc:
        typer.echo(f"warning: skipped {path.name}: {exc}", err=True)
        raise typer.Exit(1)

    saved = savings(result.raw_tokens, result.clean_tokens)
    typer.echo(
        f"{path.name} -> {result.output.name} "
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
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show per-file details."),
) -> None:
    """Convert new/changed files into .doc2md and refresh INDEX.md."""
    if not root.is_dir():
        typer.echo(f"error: not a folder: {root}", err=True)
        raise typer.Exit(1)

    report = sync_folder(root, pdf_engine=pdf_engine, model=model)
    typer.echo(
        f"sync: {report.converted} converted, {report.cached} cached, "
        f"{report.counts['removed']} removed, {report.failed} failed -> .doc2md/"
    )
    if verbose:
        _print_batch(report)


@app.command()
def summary(
    paths: list[Path] = typer.Argument(..., help="Files or one project folder."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show per-file details."),
) -> None:
    """Report raw versus clean token counts."""
    if len(paths) == 1 and paths[0].is_dir():
        _summary_folder(paths[0], pdf_engine=pdf_engine, model=model, verbose=verbose)
        return

    results = []
    for path in paths:
        if not path.is_file():
            typer.echo(f"warning: skipped {path}: not a file", err=True)
            continue
        try:
            results.append(analyze_file(path, pdf_engine=pdf_engine, model=model))
        except ConversionError as exc:
            typer.echo(f"warning: skipped {path.name}: {exc}", err=True)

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


def _summary_folder(
    root: Path, *, pdf_engine: str, model: str, verbose: bool
) -> None:
    root = root.resolve()
    config = cache_config(model, pdf_engine)
    cache = load_cache(root, config)

    if cache.entries and cache.config_matches:
        if verbose:
            for rel, entry in sorted(cache.entries.items()):
                typer.echo(
                    f"  {rel}: "
                    f"{_format_delta(entry.raw_tokens, entry.clean_tokens)} "
                    f"({savings(entry.raw_tokens, entry.clean_tokens):.0f}%)"
                )
        last = cache.last_run
        typer.echo(
            f"Files converted: {last.get('converted', len(cache.entries))} "
            f"(cached: {last.get('cached', 0)})"
        )
        _print_totals(
            sum(entry.raw_tokens for entry in cache.entries.values()),
            sum(entry.clean_tokens for entry in cache.entries.values()),
        )
        return

    results = []
    for path in iter_documents(root):
        try:
            results.append(analyze_file(path, pdf_engine=pdf_engine, model=model))
        except ConversionError as exc:
            typer.echo(
                f"warning: skipped {path.relative_to(root)}: {exc}", err=True
            )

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
    typer.echo(f"Files analyzed: {len(results)} (no cache; run `doc2md sync .`)")
    _print_totals(
        sum(result.raw_tokens for result in results),
        sum(result.clean_tokens for result in results),
    )
