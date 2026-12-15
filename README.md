# doc2ctx

[![CI](https://github.com/Muhaiminurrashid/doc2ctx/actions/workflows/ci.yml/badge.svg)](https://github.com/Muhaiminurrashid/doc2ctx/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

Convert PDF, PPTX and DOCX documents into clean, token-efficient Markdown
context for AI assistants and coding agents.

## Install

Install the published release wheel:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install https://github.com/Muhaiminurrashid/doc2ctx/releases/download/v0.2.0/doc2ctx-0.2.0-py3-none-any.whl
```

Or install a specific git ref:

```bash
pip install "git+https://github.com/Muhaiminurrashid/doc2ctx.git@v0.2.0"
```

For development (adds pytest and Ruff):

```bash
pip install -e ".[dev]"
```

The `doc2ctx` distribution is currently released through GitHub rather than
PyPI.

## Usage

```bash
# Convert one file next to the original
doc2ctx convert slides.pdf

# Convert every supported file in a folder (recursively), next to each source
doc2ctx convert course/

# Plain text output
doc2ctx convert slides.pdf --text

# Show warnings and cleaning details (scanned PDFs, removed pages, etc.)
doc2ctx convert slides.pdf --verbose

# Overwrite existing output files
doc2ctx convert slides.pdf --force

# Project mode: convert into .doc2ctx/, cache unchanged files, write INDEX.md
doc2ctx sync course/

# Split a document by top-level headings; merge a folder into one file
doc2ctx convert slides.pdf --split
doc2ctx sync course/ --split --combine

# Sync, then add instructions to AGENTS.md and CLAUDE.md
doc2ctx init course/

# Report raw versus clean token counts for files or a synced folder
doc2ctx summary slides.pdf handout.docx recording.pptx --verbose
doc2ctx summary course/
```

Output is written as `<name>.md` (or `<name>.txt`) beside the source file.
`doc2ctx sync` writes to `<folder>/.doc2ctx/` and prints one summary line.
Nothing else is printed to the console unless `--verbose` is used.

### Project mode

`doc2ctx sync <folder>`:

1. finds PDF, PPTX, DOCX, PPT and DOC files recursively;
2. hashes each file and skips unchanged ones;
3. converts new or changed files into `.doc2ctx/<relative path>.md`;
4. removes entries and outputs for deleted sources;
5. writes `.doc2ctx/cache.json` and `.doc2ctx/INDEX.md`;
6. prints a short line such as
   `sync: 12 converted, 7 cached, 1 removed, 0 failed -> .doc2ctx/`.

`INDEX.md` lists every converted document with its source path, converted path,
page/slide count, clean token count and top-level headings. Agents should read
`INDEX.md` first and open only the documents they need.

Cache invalidation uses the file content hash plus the doc2ctx version, token
model and PDF engine. Failed conversions keep their previous output and are
retried on the next sync.

`doc2ctx summary <folder>` reads the cache instead of re-parsing documents. If
no cache exists it analyses the folder directly.

### Splitting and combining

`--split` splits a converted document at its top-level headings into separate
files. The heading level is chosen automatically: the highest level that occurs
more than once (so a document title followed by many sections splits on the
sections). Part names look like `topic1-02-what-is-ai.md`. When `sync` is used,
the cache records every part and `INDEX.md` lists them.

`--combine` merges all converted documents into one file with clear
separators:

- `sync --combine` writes `.doc2ctx/course.md`;
- `convert <folder> --combine` writes `course.md` (or `course.txt`) at the
  folder root.

### Agent instructions

`doc2ctx init <folder>` runs `sync`, then inserts this block into `AGENTS.md`
and `CLAUDE.md` (creating them if missing):

```markdown
Documents are pre-converted in .doc2ctx/. Read INDEX.md first and open only the sections you need. Never write scripts to parse PDFs/PPTX/DOCX yourself. If a new document appears, run `doc2ctx sync .`.
```

The block is wrapped in `<!-- doc2ctx:begin -->` / `<!-- doc2ctx:end -->`
markers, so re-running `init` updates it in place without duplicating it.
`init` keeps the split mode already recorded in the cache.

### Cleaning

Converted Markdown is normalised automatically:

- bullet glyphs (`❑ ❖ •`) become `-`, bold headings are unwrapped
- repeated headers and footers are removed
- page and slide numbers are removed
- empty pages and "Thank you"/"Questions?" slides are dropped
- lines broken mid-sentence are merged
- duplicate blank lines, list gaps and near-duplicate paragraphs are removed
- headings, tables, speaker notes and `<!-- page N -->` markers are preserved

### Token report

`doc2ctx summary` shows raw extracted tokens versus clean Markdown tokens and
the percentage saved. Counts are approximate (`~`), because different models
tokenize differently; use `--model` to pick the tiktoken encoding.

## Development

```bash
pip install -e ".[dev,release]"

ruff check .
ruff format --check .
pytest -q

python -m build
twine check dist/*
```

The test suite generates its own DOCX/PPTX/PDF fixtures, so it needs no network
or LibreOffice installation.

## Status

Version 0.2.0: single-file and folder conversion, cleaning, token reporting,
content-hash cache, `sync`, `INDEX.md`, `init`, `--split`, `--combine` and an
automated pytest suite covering extraction, cleaning, splitting, caching,
sync/init and the CLI.

## License

MIT. See [LICENSE](LICENSE).
