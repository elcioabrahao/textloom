# 0006. Parsing: built-in text parser, Docling native PDF pipeline, DOCX pages

- Status: accepted
- Date: 2026-11-29
- Requirements: TC-8, TC-12, FR-DOC-03, FR-DOC-05, FR-DOC-06, NFR-SEC-04, FR-LIC-02

## Context

Verified against docling 2.154.0 / docling-core 2.108.0 (§0.4):

- Docling does not take `.txt`.
- Its standard PDF pipeline downloads a layout model (`docling-layout-heron`, Apache-2.0) and,
  for tables, TableFormer (`docling-models`, Apache-2.0 AND CDLA-Permissive-2.0).
- Docling 2.154 has a **`NativePdfPipeline`**: no models; one `TextItem` per line with page
  and bounding box; no reading order, headings or tables.
- The Word backend reports **no page numbers** (`prov` is empty).
- `SectionHeaderItem`, `TextItem`, `TitleItem`, `TableItem` are imported from
  `docling_core.types.doc.items.*` (the package root does not export them for type checkers).

## Decision

1. **TXT/MD**: a pure-Python parser in-process (`stages/parse_text.py`). Blocks separated by a
   blank line; a form feed starts a page; headings from Markdown `#` and, in TXT, the first
   line and single-line blocks after a form feed. The canonical text is the decoded source,
   so offsets also locate the passage in the original file.
2. **PDF**: Docling `NativePdfPipeline` by default (`parsing.pdf_pipeline: native`): no model
   downloads, permissive by construction. Lines are joined into paragraphs when the vertical
   gap is under 0.6 × line height on the same page. `pdf_pipeline: standard` uses the layout
   model, checked against the licence policy through the model registry; tables stay off until
   TableFormer is opted in.
3. **DOCX**: Docling for structure (title, headings, paragraphs, tables). Pages are read from
   Word's own markers (`w:br w:type="page"` and `w:lastRenderedPageBreak`) in
   `word/document.xml` and matched to Docling items in order.
4. Canonical text for PDF/DOCX is the units joined by a blank line; for every unit
   `text[start:end] == unit.text` (tested with Hypothesis for TXT, and on all fixtures).
5. PDF/DOCX parse in a **subprocess** (`python -m textloom.stages.parse_worker`) with a timeout
   and `RLIMIT_AS` where the OS enforces it (not macOS). The child gets the parent's package
   path on `PYTHONPATH`. A crash or timeout raises a typed error for that document only.
6. `needs_ocr`: a PDF with fewer than `needs_ocr_min_chars_per_page` (default 20) characters
   per page.

## Consequences

- The default install never downloads parsing models; quality on complex layouts (columns,
  tables) is lower than the standard pipeline. The format-loss test (FR-EVAL-04, M3) will say
  whether `standard` should become the default; that would be a new ADR.
- DOCX pages depend on Word having saved `lastRenderedPageBreak` markers; documents written by
  other tools may report fewer pages than a viewer shows.
- Each PDF/DOCX parse costs a process start (~1 s, mostly the Docling import). The M1 worker
  should keep a warm parser process per worker.
