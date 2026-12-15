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

# Convert every supported file in a folder (recursively), next to each source
doc2md convert course/

# Plain text output
doc2md convert slides.pdf --text

# Show warnings and cleaning details (scanned PDFs, removed pages, etc.)
doc2md convert slides.pdf --verbose

# Project mode: convert into .doc2md/, cache unchanged files, write INDEX.md
doc2md sync course/

# Report raw versus clean token counts for files or a synced folder
doc2md summary slides.pdf handout.docx recording.pptx --verbose
doc2md summary course/
```

Output is written as `<name>.md` (or `<name>.txt`) beside the source file.
`doc2md sync` writes to `<folder>/.doc2md/` and prints one summary line.
Nothing else is printed to the console unless `--verbose` is used.

### Project mode

`doc2md sync <folder>`:

1. finds PDF, PPTX, DOCX, PPT and DOC files recursively;
2. hashes each file and skips unchanged ones;
3. converts new or changed files into `.doc2md/<relative path>.md`;
4. removes entries and outputs for deleted sources;
5. writes `.doc2md/cache.json` and `.doc2md/INDEX.md`;
6. prints a short line such as
   `sync: 12 converted, 7 cached, 1 removed, 0 failed -> .doc2md/`.

`INDEX.md` lists every converted document with its source path, converted path,
page/slide count, clean token count and top-level headings. Agents should read
`INDEX.md` first and open only the documents they need.

Cache invalidation uses the file content hash plus the doc2md version, token
model and PDF engine. Failed conversions keep their previous output and are
retried on the next sync.

`doc2md summary <folder>` reads the cache instead of re-parsing documents. If
no cache exists it analyses the folder directly.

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

Step 3: single-file and folder conversion, cleaning, token reporting,
content-hash cache, `sync` and `INDEX.md`. `init`, splitting and combining
arrive later.
