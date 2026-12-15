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

# Show warnings (scanned PDFs, etc.)
doc2md convert slides.pdf --verbose
```

Output is written as `<name>.md` (or `<name>.txt`) beside the source file.
Nothing is printed to the console except a short summary line.

## Status

Step 1: single-file conversion for PDF, PPTX and DOCX.
