# doc2md

Convert PDF, PPTX and DOCX documents into clean, token-efficient Markdown for
AI assistants and coding agents.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

For development (adds pytest):

```bash
pip install -e ".[dev]"
```

## Usage

```bash
# Convert one file next to the original
doc2md convert slides.pdf

# Plain text output
doc2md convert slides.pdf --text

# Show warnings and cleaning details (scanned PDFs, removed pages, etc.)
doc2md convert slides.pdf --verbose

# Report raw versus clean token counts for several files
doc2md summary slides.pdf handout.docx recording.pptx --verbose
```

Output is written as `<name>.md` (or `<name>.txt`) beside the source file.
Nothing is printed to the console except a short summary line.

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

`doc2md summary` shows raw extracted tokens versus clean Markdown tokens and
the percentage saved. Counts are approximate (`~`), because different models
tokenize differently; use `--model` to pick the tiktoken encoding.

## Status

Step 2: single-file conversion plus cleaning and token reporting.
Folder mode, caching, `sync`, `init`, splitting and combining arrive later.
