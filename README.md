# doc2ctx

[![CI](https://github.com/Muhaiminurrashid/doc2ctx/actions/workflows/ci.yml/badge.svg)](https://github.com/Muhaiminurrashid/doc2ctx/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Muhaiminurrashid/doc2ctx?label=release)](https://github.com/Muhaiminurrashid/doc2ctx/releases)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

Convert PDF, PPTX and DOCX documents into clean, token-efficient Markdown
context for AI assistants and coding agents. Legacy PPT and DOC files are
supported when LibreOffice is installed.

## Why doc2ctx

- **Less noise:** removes repeated headers, page numbers, boilerplate slides,
  broken lines and duplicate content.
- **Agent-friendly project mode:** keeps converted documents in `.doc2ctx/`,
  caches unchanged sources, and writes an `INDEX.md` agents can read first.
- **Measurable:** reports raw extracted tokens versus clean Markdown tokens.
- **Live progress:** shows a progress bar and percentage for folder conversions, syncs and long PDFs.
- **Auto-updating:** installed releases check GitHub for newer versions and update in the background.
- **Local and simple:** one CLI, no service, no API key.

## Install

The distribution is currently released through GitHub rather than PyPI.

Install the latest release wheel:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install https://github.com/Muhaiminurrashid/doc2ctx/releases/download/v0.8.0/doc2ctx-0.8.0-py3-none-any.whl
```

Windows activation:

```powershell
.venv\Scripts\Activate.ps1
```

Or install a specific git ref:

```bash
pip install "git+https://github.com/Muhaiminurrashid/doc2ctx.git@v0.8.0"
```

For development, clone first:

```bash
git clone https://github.com/Muhaiminurrashid/doc2ctx.git
cd doc2ctx
pip install -e ".[dev]"
```

See [Releases](https://github.com/Muhaiminurrashid/doc2ctx/releases) for the
latest wheel and source archive.

## Automatic updates

When installed from a release wheel, `doc2ctx` checks GitHub Releases at most
once per day. If a newer release exists, it downloads the matching wheel,
verifies its SHA-256 digest, and installs it into the same Python environment
after the current command finishes. The next command uses the new version.

- Disable checks with `doc2ctx --no-update <command>` or
  `DOC2CTX_NO_UPDATE=1`.
- Editable/source installs and CI are skipped automatically.
- Read-only or system-wide installs cannot update themselves; the failed update
  is logged and the command still runs normally.
- Versions before `0.8.0` do not contain the updater, so they need one manual
  upgrade first.

## Quick start

```bash
# Convert one document next to the source
doc2ctx convert slides.pdf

# Convert a folder recursively
doc2ctx convert course/

# Convert a scanned PDF with OCR
doc2ctx convert scanned.pdf --ocr --ocr-lang eng

# Project mode: convert into .doc2ctx/, cache unchanged files, write INDEX.md
doc2ctx sync course/
```

Typical output:

```text
  [########################] 100% 12/12  done
sync: 12 converted, 0 cached, 0 removed, 0 failed -> .doc2ctx/
```

The progress bar is shown only in an interactive terminal. Pass
`--no-progress` or set `DOC2CTX_NO_PROGRESS=1` to disable it.

Then open the generated Markdown, or point an agent at
`.doc2ctx/INDEX.md` first.

## Requirements and supported formats

| Requirement | Details |
| --- | --- |
| Python | 3.10 or newer |
| PDF | `.pdf` |
| PowerPoint | `.pptx` |
| Word | `.docx` |
| Legacy Office | `.ppt`, `.doc` with LibreOffice (`soffice` or `libreoffice`) installed |
| OCR | Scanned PDFs with `--ocr` use Tesseract when installed, otherwise the bundled RapidOCR (ONNX) backend; no manual install is required |
| Platform | Tested on Linux in CI; macOS and Windows are expected to work but are not continuously tested |

The default install includes RapidOCR and ONNX Runtime (with bundled models for
the default OCR language), which makes the install larger but enables OCR out
of the box.

PDF extraction defaults to `pymupdf4llm`. Use `--pdf-engine markitdown` to try
the markitdown PDF engine instead.

For scanned or image-only PDFs, pass `--ocr`. Pages that contain little or no
embedded text are rasterized with PyMuPDF and read with Tesseract or RapidOCR;
digital pages keep their existing text. OCR requires the `pymupdf4llm` PDF
engine. By default `--ocr-engine auto` prefers Tesseract when it is installed
and falls back to RapidOCR otherwise. Use `--ocr-engine tesseract` or
`--ocr-engine rapidocr` to force one backend. Select languages with
`--ocr-lang`, for example `--ocr-lang eng`; Tesseract also accepts combined
languages such as `--ocr-lang eng+ben`, while RapidOCR handles one language at
a time.

## Commands

### `convert`

Convert a file or folder, writing Markdown beside each source:

```bash
doc2ctx convert slides.pdf
doc2ctx convert course/
doc2ctx convert slides.pdf --text
doc2ctx convert slides.pdf --verbose
doc2ctx convert slides.pdf --force
doc2ctx convert scanned.pdf --ocr --ocr-lang eng
doc2ctx convert scanned.pdf --ocr --ocr-engine rapidocr
```

Output is `<name>.md` or `<name>.txt`. Existing output is not overwritten
unless `--force` is passed. Folder conversions and single-file conversions show
a live progress bar with percentage in interactive terminals.

### `sync`

Convert into a managed project directory, skipping unchanged files:

```bash
doc2ctx sync course/
doc2ctx sync course/ --split
doc2ctx sync course/ --combine
doc2ctx sync course/ --ocr --ocr-lang eng
```

`sync` writes to `<folder>/.doc2ctx/`, updates the cache and index, removes
outputs for deleted sources, and prints one summary line. It exits nonzero when
any file fails to convert. An interactive progress bar shows the current phase,
percentage and per-file status.

### `init`

Run `sync`, then add an instruction block to `AGENTS.md` and `CLAUDE.md`:

```bash
doc2ctx init course/
doc2ctx init course/ --split
doc2ctx init course/ --no-split
```

Without an explicit split flag, `init` keeps the split mode already recorded in
the project cache.

### `summary`

Report token counts without writing converted files:

```bash
doc2ctx summary slides.pdf handout.docx recording.pptx
doc2ctx summary course/ --verbose
```

## Project mode

`doc2ctx sync <folder>`:

1. finds PDF, PPTX, DOCX, PPT and DOC files recursively;
2. hashes each file and skips unchanged ones;
3. converts new or changed files into `.doc2ctx/<relative path>.md`;
4. removes entries and outputs for deleted sources;
5. writes `.doc2ctx/cache.json` and `.doc2ctx/INDEX.md`;
6. prints a summary such as
   `sync: 12 converted, 7 cached, 1 removed, 0 failed -> .doc2ctx/`.

`.doc2ctx/` contains converted Markdown, `cache.json`, and `INDEX.md`.
`INDEX.md` lists each source, converted path, page/slide count, clean token
count, and top-level headings. Commit `.doc2ctx/` if agents should consume it
directly; ignore it if it is always regenerated.

Cache invalidation uses the file content hash plus the doc2ctx version, token
model, PDF engine, OCR settings and split mode. Failed conversions keep their
previous output when they still exist and are retried on the next sync; files
that now extract no text have stale outputs removed.

## Splitting and combining

`--split` splits a converted document at its top-level headings. The heading
level is chosen automatically: the highest level that occurs more than once.
Part names look like `topic1-02-what-is-ai.md`. In project mode, the cache and
`INDEX.md` record every part.

`--combine` merges converted documents into one file with clear separators:

- `sync --combine` writes `.doc2ctx/course.md`;
- `convert <folder> --combine` writes `course.md` or `course.txt` at the folder
  root.

## Agent instructions

`doc2ctx init <folder>` inserts this block into `AGENTS.md` and `CLAUDE.md`:

```markdown
<!-- doc2ctx:begin -->
## Pre-converted documents

Documents are pre-converted in .doc2ctx/. Read INDEX.md first and open only the sections you need. Never write scripts to parse PDFs/PPTX/DOCX yourself. If a new document appears, run `doc2ctx sync .`.
<!-- doc2ctx:end -->
```

The block is wrapped in `<!-- doc2ctx:begin -->` / `<!-- doc2ctx:end -->`, so
re-running `init` updates it in place without duplicating it.

## Cleaning and token reports

Converted Markdown is normalised automatically:

- bullet glyphs (`❑ ❖ •`) become `-`, bold headings are unwrapped;
- repeated headers and footers are removed;
- page and slide numbers are removed;
- empty pages and "Thank you"/"Questions?" slides are dropped;
- lines broken mid-sentence are merged;
- duplicate blank lines, list gaps and near-duplicate paragraphs are removed;
- headings, tables, speaker notes and `<!-- page N -->` markers are preserved.

`doc2ctx summary` shows raw extracted tokens versus clean Markdown tokens and
the percentage saved. Counts are approximate (`~`) because different models
tokenize differently. Use `--model` to choose the tiktoken encoding.

## Common options

| Option | Used by | Meaning |
| --- | --- | --- |
| `--pdf-engine auto\|pymupdf4llm\|markitdown` | `convert`, `sync`, `init`, `summary` | PDF extraction engine |
| `--ocr` | `convert`, `sync`, `init`, `summary` | OCR scanned PDF pages with Tesseract or RapidOCR (needs `pymupdf4llm`) |
| `--ocr-lang LANGS` | `convert`, `sync`, `init`, `summary` | OCR language(s), default `eng`; Tesseract accepts `eng+ben`, RapidOCR one language |
| `--ocr-engine auto\|tesseract\|rapidocr` | `convert`, `sync`, `init`, `summary` | OCR backend; `auto` prefers Tesseract if installed, else RapidOCR |
| `--model NAME` | `convert`, `sync`, `init`, `summary` | Token-counting model |
| `--split` | `convert`, `sync`, `init` | Split by top-level headings |
| `--no-split` | `init` | Force unsplit output |
| `--combine` | `convert`, `sync`, `init` | Merge output into a course file |
| `--force` | `convert` | Overwrite existing output files |
| `--verbose` | all commands | Show per-file details and warnings |
| `--no-update` | all commands (before the command) | Disable automatic update checks |
| `--no-progress` | `convert`, `sync`, `init`, `summary` | Disable the live progress bar |

Run `doc2ctx <command> --help` for the complete reference.

## Limitations

- OCR is opt-in. RapidOCR is bundled, while Tesseract is optional and used
  automatically when installed. Without `--ocr`, scanned or image-only PDFs may
  produce little or no text.
- RapidOCR handles one language at a time and may download additional language
  models on first use; use Tesseract for combined languages such as `eng+ben`.
- OCR quality depends on scan resolution, layout and language data; complex
  tables and layout are not preserved as precisely as in digital PDFs.
- Password-protected or malformed documents may fail.
- Legacy `.ppt` and `.doc` conversion requires LibreOffice.
- Token counts are approximate and model-dependent.
- PDF layout quality depends on the selected PDF engine.

## Troubleshooting

- **Empty PDF output:** the file is probably scanned. Re-run with `--ocr` (the
  bundled RapidOCR backend needs no extra install), or use a searchable PDF.
- **OCR reports an unsupported language:** RapidOCR supports one language at a
  time and a fixed language set. Try `--ocr-lang eng`, install Tesseract and
  the needed language data (for example `tesseract-ocr-eng` on Debian/Ubuntu),
  and choose `--ocr-engine tesseract`; check `tesseract --list-langs`.
- **Legacy Office file fails:** install LibreOffice so `soffice` or
  `libreoffice` is on `PATH`.
- **Output already exists:** pass `--force` to `convert`, or use `sync` for
  managed outputs.
- **Documents under a skipped directory are ignored:** discovery ignores hidden
  entries plus `.venv`, `venv`, `node_modules`, `__pycache__`, `build` and
  `dist` by design.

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

## Contributing

Bug reports and feature requests are welcome in
[Issues](https://github.com/Muhaiminurrashid/doc2ctx/issues). Keep changes
focused, add tests, and run the development checks above before opening a pull
request.

## Links

- [Releases](https://github.com/Muhaiminurrashid/doc2ctx/releases)
- [Changelog](CHANGELOG.md)
- [Issues](https://github.com/Muhaiminurrashid/doc2ctx/issues)
- [Security policy](SECURITY.md)

## License

MIT. See [LICENSE](LICENSE).
