# Format-loss test — Text2KGBench subset `ci` — Textloom 0.0.1

- Dataset: Text2KGBench commit `50a3d255371b8817cdff70fd88459ac82b339cfe`; data not redistributed (ADR 0012). The sentences of each ontology are rendered as one document (title, paragraphs of three sentences) in every layout and parsed by the normal parse stage (FR-EVAL-04, ADR 0025).
- ΔF1 is against the `txt` rendering of the same documents through the same system. Intact: share of benchmark sentences found whole in the parsed text. Unattributed: predicted facts whose evidence matches no benchmark sentence.

| System | Layout | P | R | F1 | ΔF1 vs txt | Intact | Unattributed / predicted | Failed docs | Parse s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rules | txt | 0.074 | 0.051 | 0.057 | — | 100% | 16 / 253 | 0 | 0.0 |
| rules | pdf-1col | 0.069 | 0.046 | 0.052 | -0.005 | 100% | 16 / 253 | 0 | 47.33 |
| rules | pdf-2col | 0.069 | 0.046 | 0.052 | -0.005 | 100% | 16 / 253 | 0 | 42.89 |
| rules | pdf-headers | 0.071 | 0.048 | 0.053 | -0.003 | 100% | 27 / 269 | 0 | 43.26 |
| rules | pdf-table | 0.071 | 0.048 | 0.053 | -0.003 | 100% | 9 / 251 | 0 | 42.75 |
| rules | docx-1col | 0.074 | 0.051 | 0.057 | +0.000 | 100% | 16 / 253 | 0 | 40.93 |
| rules | docx-2col | 0.074 | 0.051 | 0.057 | +0.000 | 100% | 16 / 253 | 0 | 41.02 |
| rules | docx-headers | 0.074 | 0.051 | 0.057 | +0.000 | 100% | 16 / 253 | 0 | 41.13 |
| rules | docx-table | 0.077 | 0.054 | 0.059 | +0.003 | 100% | 18 / 271 | 0 | 40.99 |
| hybrid | txt | 0.127 | 0.107 | 0.108 | — | 100% | 7 / 374 | 0 | 0.0 |
| hybrid | pdf-1col | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 7 / 374 | 0 | 47.33 |
| hybrid | pdf-2col | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 7 / 374 | 0 | 42.89 |
| hybrid | pdf-headers | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 12 / 380 | 0 | 43.26 |
| hybrid | pdf-table | 0.125 | 0.105 | 0.107 | -0.002 | 100% | 5 / 372 | 0 | 42.75 |
| hybrid | docx-1col | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 7 / 374 | 0 | 40.93 |
| hybrid | docx-2col | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 7 / 374 | 0 | 41.02 |
| hybrid | docx-headers | 0.127 | 0.107 | 0.108 | +0.000 | 100% | 7 / 374 | 0 | 41.13 |
| hybrid | docx-table | 0.116 | 0.090 | 0.094 | -0.014 | 100% | 13 / 383 | 0 | 40.99 |
| hybrid-soft | txt | 0.236 | 0.201 | 0.205 | — | 100% | 10 / 613 | 0 | 0.0 |
| hybrid-soft | pdf-1col | 0.236 | 0.201 | 0.205 | +0.000 | 100% | 10 / 613 | 0 | 47.33 |
| hybrid-soft | pdf-2col | 0.236 | 0.201 | 0.205 | +0.000 | 100% | 10 / 613 | 0 | 42.89 |
| hybrid-soft | pdf-headers | 0.240 | 0.202 | 0.208 | +0.003 | 100% | 16 / 621 | 0 | 43.26 |
| hybrid-soft | pdf-table | 0.237 | 0.202 | 0.206 | +0.001 | 100% | 8 / 614 | 0 | 42.75 |
| hybrid-soft | docx-1col | 0.236 | 0.201 | 0.205 | +0.000 | 100% | 10 / 613 | 0 | 40.93 |
| hybrid-soft | docx-2col | 0.236 | 0.201 | 0.205 | +0.000 | 100% | 10 / 613 | 0 | 41.02 |
| hybrid-soft | docx-headers | 0.236 | 0.201 | 0.205 | +0.000 | 100% | 10 / 613 | 0 | 41.13 |
| hybrid-soft | docx-table | 0.226 | 0.182 | 0.190 | -0.015 | 100% | 17 / 626 | 0 | 40.99 |

## Reading

- Rendering: reportlab (PDF) and python-docx (DOCX); parsing: Docling 2 in the isolated parse
  child, PDF `native` pipeline (the default). CPU only, Apple silicon laptop. Parse seconds
  are the total for the 29 documents of a layout.
- **Every layout keeps every sentence whole** (Intact 100 %), and one or two columns cost
  nothing in either format.
- **DOCX tables are the one real loss** (hybrid −0.014, hybrid-soft −0.015). Docling exports a
  DOCX table as one Markdown table unit; spaCy then segments sentences across rows, so the last
  sentence of one cell is joined with the row number and the first sentence of the next cell,
  and relations mix across cells. PDF tables lose little because the native pipeline does not
  detect them: cells come out as plain paragraphs.
- **PDF running headers and footers reach the body text** with the native pipeline (DOCX
  headers do not). F1 hardly moves, but a few facts are read in them (hybrid: 12 unattributed
  facts against 7 for TXT). They are not benchmark errors, yet in a real corpus they are noise
  that goes to review.
- The `txt` reference runs whole documents: hybrid F1 0.108 against 0.111 sentence by
  sentence in the main report (reference resolution now crosses sentences; switching it off
  gives 0.094 on the same documents).

## Follow-ups (M3 item 9 or later)

1. Sentences inside table units: segment per cell (or per row) before spaCy, so a sentence
   never crosses a cell boundary.
2. PDF furniture: drop running headers and footers in the native pipeline (repeated short
   lines at the top and bottom of pages), or document that the `standard` pipeline (layout
   model) removes them.
