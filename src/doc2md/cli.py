"""Command line interface."""

from __future__ import annotations

from pathlib import Path

import typer

from .model import ConversionError
from .pipeline import convert_file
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


@app.command()
def convert(
    path: Path = typer.Argument(..., help="File to convert."),
    text: bool = typer.Option(False, "--text", help="Write plain .txt instead of .md."),
    pdf_engine: str = typer.Option(
        "auto", "--pdf-engine", help="PDF engine: auto, pymupdf4llm or markitdown."
    ),
    model: str = typer.Option(
        DEFAULT_MODEL, "--model", help="Model name used for token counting."
    ),
    verbose: bool = typer.Option(False, "--verbose", help="Show warnings and details."),
) -> None:
    """Convert a single document next to the original file."""
    if not path.exists():
        typer.echo(f"error: no such file: {path}", err=True)
        raise typer.Exit(1)
    if not path.is_file():
        typer.echo("error: folder mode arrives in step 3", err=True)
        raise typer.Exit(1)

    try:
        result = convert_file(
            path, as_text=text, pdf_engine=pdf_engine, model=model
        )
    except ConversionError as exc:
        typer.echo(f"warning: skipped {path.name}: {exc}", err=True)
        raise typer.Exit(1)

    saved = savings(result.raw_tokens, result.clean_tokens)
    typer.echo(
        f"{path.name} -> {result.output.name} "
        f"({result.page_count} {result.extraction.label}s, "
        f"{_format_tokens(result.raw_tokens)} -> "
        f"{_format_tokens(result.clean_tokens)} tokens, "
        f"{saved:.0f}% saved)"
    )
    if verbose:
        for warning in result.warnings:
            typer.echo(f"  warning: {warning}")
        typer.echo("  token counts are approximate; other models tokenize differently")
