# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.8.0] - 2026-12-24

### Added

- Automatic updates from GitHub Releases: installed wheel releases check for a
  newer version at most once per day, verify the wheel SHA-256 digest and file
  metadata, and install it in the same Python environment after the current
  command exits.
- Update checks are enabled by default and can be disabled with `--no-update`
  or `DOC2CTX_NO_UPDATE=1`.
- Successful updates show a one-time notice on the next run; failed updates are
  logged to the user cache without affecting command exit codes.

### Changed

- Editable/source installs, CI environments and read-only installations never
  self-update.
- Added `packaging` as a runtime dependency for semantic version comparison.

## [0.7.0] - 2026-12-17

### Added

- Live terminal progress bars with percentage and file or phase labels for
  folder `convert`, `sync`, `init`, `summary`, and single-file `convert`.
- PDF OCR reports per-page progress, and single-file conversion reports
  extracting, cleaning, writing, counting and done stages.
- `--no-progress` on `convert`, `sync`, `init` and `summary`, plus
  `DOC2CTX_NO_PROGRESS` to disable progress in scripts.
- Progress rendering adapts to terminal width, sanitizes labels, handles wide
  Unicode characters and is disabled automatically when stderr is not a TTY.

### Fixed

- Stage callbacks and progress-rendering failures no longer abort a conversion.
- Combined folder progress includes cache-save, combine and index phases.

## [0.6.0] - 2026-12-16

### Added

- Output planning now reserves generated `INDEX.md` and `course.md` names and
  disambiguates case-insensitive or nested path collisions.
- `summary` detects added, changed and missing documents, and refreshes cached
  file metadata after a sync hit.
- Shared Markdown table-cell escaping for DOCX, PPTX and `INDEX.md`.

### Fixed

- `sync` and `init` now exit nonzero after conversion failures and show
  warnings without requiring `--verbose`.
- Malformed cache JSON and malformed cache entry metadata are handled without
  crashing or silently dropping valid entries.
- Combined course files no longer delete user-owned files; stale generated
  files are still cleaned up.
- Removals run before conversions so a new source can safely reuse a deleted
  source's output path.
- Plain-text output unescapes table-cell pipes and backslashes correctly.
- `convert --combine` keeps an existing course file and warns instead of
  deleting it when there is nothing to combine.

## [0.5.0] - 2026-12-16

### Added

- Bundled RapidOCR (ONNX) OCR backend for scanned PDFs, so `--ocr` works
  without installing the Tesseract system package. `--ocr-engine` selects
  `auto`, `tesseract` or `rapidocr`; `auto` prefers Tesseract when available
  and otherwise falls back to RapidOCR.
- OCR engine choice is part of the project cache configuration.
- Real RapidOCR integration test.

### Changed

- OCR no longer requires Tesseract. Tesseract remains supported and is still
  used automatically when installed. RapidOCR handles one OCR language at a
  time; extra RapidOCR language models may be downloaded on first use.

## [0.4.0] - 2026-12-16

### Added

- OCR support for scanned PDFs with `--ocr` and `--ocr-lang` across `convert`,
  `sync`, `init` and `summary`. Pages with little or no embedded text are
  rasterized with PyMuPDF and read with Tesseract.
- OCR settings are part of the project cache configuration, so changing OCR
  options triggers reconversion.
- Real Tesseract integration test in CI where Tesseract is installed.

### Fixed

- Do not keep stale cached entries when reconversion fails under changed
  configuration.

### Changed

- OCR requires the Tesseract executable and the requested language pack(s).
  `--ocr` is only available with the `pymupdf4llm` PDF engine.

## [0.3.0] - 2026-12-16

### Added

- `--force` for `convert` to overwrite existing output files explicitly.
- Direct test coverage for `INDEX.md` generation.

### Fixed

- Prevent `convert` from overwriting existing output files by default, reserve
  combined output paths, and return nonzero when folder conversions fail.
- Ignore Markdown headings inside fenced code blocks in `INDEX.md`, and escape
  table cells and links safely.
- Preserve the cached split mode when `init` runs with a different model or PDF
  engine.

### Changed

- Update GitHub Actions to `actions/checkout@v7`,
  `actions/setup-python@v7` and `actions/upload-artifact@v7`.
- Document release-based installation and public project guidance.

## [0.2.0] - 2026-12-16

### Added

- Convert single files or folders of PDF, PPTX and DOCX documents to Markdown
  or plain text.
- Optional legacy `.ppt` and `.doc` conversion through LibreOffice.
- Markdown cleaning: bullet glyphs, repeated headers/footers, page numbers,
  junk pages, broken lines, list gaps and duplicate content.
- Approximate raw-versus-clean token reports through `doc2ctx summary`.
- Project mode with content-hash cache, `.doc2ctx/` output, `sync`, and
  `INDEX.md`.
- `doc2ctx init` to add instructions to `AGENTS.md` and `CLAUDE.md`.
- `--split` for heading-based parts and `--combine` for a single course file.
- Split-aware cache entries, index rows and stale-output cleanup.
- Pytest suite covering discovery, extraction, cleaning, splitting, pipeline,
  cache, sync, init and CLI behavior.
- GitHub Actions CI, release workflow, MIT license and package metadata.

### Fixed

- Ignore Markdown headings inside fenced code blocks when splitting.
- Preserve split output and cache entries when a changed source fails
  reconversion.
- Remove stale combined course files when a folder no longer has documents.
- Pin `pymupdf4llm` below 2.0 on Python 3.10 so PyMuPDF is installed.

### Changed

- Bump the package version from `0.1.0` to `0.2.0`.
- Existing `0.1.0` caches are invalidated once and documents are reconverted.
- Rename the project, distribution, CLI command and cache directory from
  `doc2md`/`.doc2md` to `doc2ctx`/`.doc2ctx`. Old caches are not read.

[0.8.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Muhaiminurrashid/doc2ctx/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Muhaiminurrashid/doc2ctx/releases/tag/v0.2.0
