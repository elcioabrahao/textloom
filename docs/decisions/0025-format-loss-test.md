# 0025. Format-loss test

- Status: accepted
- Date: 2026-12-05
- Requirements: FR-EVAL-04, FR-DOC-03, ADR 0012

## Context

FR-EVAL-04 asks for the F1 drop when benchmark sentences are rendered to PDF and DOCX instead
of plain text. Text2KGBench gold is per sentence, but real documents put sentences in
paragraphs, columns, tables and pages with furniture. The test must use the normal parse stage
and not need a second gold standard.

## Decision

- `textloom bench format-loss` (in `evaluation/format_loss.py`). One document per benchmark
  ontology: the ontology title, then paragraphs of three benchmark sentences.
- Layouts: `txt` (the reference) and, for PDF (reportlab) and DOCX (python-docx): `1col`,
  `2col`, `headers` (running header, page-number footer, a page break after each paragraph)
  and `table` (each paragraph in a cell of a two-column table). Renderings are deterministic.
- Each rendering goes through `parse_bytes` with the default parsing configuration (Docling
  in its isolated child, PDF `native` pipeline), then the same pipeline system.
- Facts are attributed back to a benchmark sentence through their evidence: the parsed
  sentence the fact was read in, ranked against the benchmark sentences by "holds the
  subject", "holds the object", then word overlap (at least half of the sentence's words). The
  per-sentence Text2KGBench metric then applies unchanged. Facts that match no sentence are
  reported as unattributed.
- The drop is measured against the `txt` *document*, not against the sentence-by-sentence
  benchmark run: documents give the pipeline cross-sentence context, so absolute F1 differs a
  little from the main report, and only the drop isolates the formats.
- Pipeline systems without an LLM only (`rules`, `hybrid`, `hybrid-soft`; default
  `rules,hybrid`): the test is about parsing, so it runs at no model cost. reportlab and
  python-docx join the `eval` extra (BSD-3-Clause, MIT; already in `THIRD_PARTY.md`).
- Committed reports carry metrics only, never benchmark text (ADR 0012).

## Consequences

- A parser change shows up as a number. The first run is in
  `docs/benchmarks/results/2026-12-05-ci-format-loss.md`.
- Attribution by evidence can misplace a fact when a parser merges two sentences that share
  both entities; the ranking makes this rare, and it affects every layout the same way.
- Not covered: scanned PDFs (OCR is v2), hyphenation, footnotes and figures.
