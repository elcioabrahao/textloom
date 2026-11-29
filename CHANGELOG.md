# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

### Added — M1 Extraction

- Pipeline runtime with stages from the `textloom.stages` entry point; models loaded only
  through the registry, pinned revisions, offline in production (FR-EXT-01, FR-EXT-09).
- Stages: `linguistic` (spaCy), `mentions_lexical` (PhraseMatcher on LOWER/ORTH/LEMMA),
  `mentions_gliner` (gliner_multi-v2.1), `mentions_ner` (rules baseline), `linking` (exact,
  lemma, fuzzy, embeddings), `values` (numbers, units, dates), `relations` (rules +
  GLiNER-relex, domain/range), `adjudicator` (optional LLM), `validation` (domain, range,
  datatype, cardinality, disjointness, SHACL) (FR-EXT-02..08, FR-VAL-01..03).
- Facts with located evidence; Turtle/JSON-LD with PROV-O and Web Annotation (FR-OUT-01).
- Jobs with per-document leases, resumability, reuse of unchanged documents, cancel,
  `only_failed`; `textloom worker` (FR-EXT-10, NFR-DEP-04).
- Tools: `start_extraction_job`, `get_job`, `cancel_job`, `list_facts`, `get_evidence`,
  `export_results`, `run_benchmark`, `compare_runs`; two-call confirm (FR-AGT-03); job
  resources; `extract_from_corpus` prompt.
- Guide: stages through `review`/`maintain`; signals G3, G4, G7 (facts), G9, G12, G13, G14 and
  the run step; facts/coverage/benchmark deliverables.
- Text2KGBench harness: fetch script, adapter, metrics, four systems, `textloom bench`
  (FR-EVAL-01..03, FR-EVAL-06).
- `textloom models download|list`.
- Model providers: OpenRouter (OpenAI-compatible; DeepSeek V4 Flash for the `llm-only`
  baseline) and TypeSafe Jev as adjudicator (ADR 0015).
- First Text2KGBench results (CI subset, four systems) in `docs/benchmarks/results/`.

### Added — M0 Foundation

- Project scaffolding (uv, ruff, pyright strict, pytest, CI).
- Settings and operator configuration file; typed errors with hints (FR-AGT-04).
- State store (SQLAlchemy 2, SQLite/PostgreSQL, Alembic) with audit log.
- Storage layer over fsspec with a bucket allowlist (FR-DOC-01, FR-DOC-02).
- Corpus registration and refresh with SHA-256, ETag and per-document state (FR-DOC-04, -07).
- Parsing: TXT/MD built-in; PDF and DOCX through Docling in an isolated process, with pages,
  sections and character offsets (FR-DOC-05, NFR-SEC-04).
- Ontology loaders: file, Git tag, Lakeloom MCP resources (FR-ONT-01, FR-ONT-07).
- Deterministic profile compiler with guidance-quality report and workspace overrides
  (FR-ONT-02..05).
- Model registry with licence policy (FR-LIC-01, FR-LIC-02).
- Guide: `get_next_steps` with stages setup/calibrate/extract, signals G1, G2, G10, G11,
  deliverables and `next` hints (FR-GDE-01..10).
- MCP server (SDK 2.x): 11 tools, `start_here` prompt, workspace resources; OAuth resource
  server over Streamable HTTP (NFR-SEC-01).
- CLI: `serve`, `worker` (stub), `compile-profile`, `parse`, `db-upgrade`.
