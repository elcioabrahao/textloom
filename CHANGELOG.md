# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-06

First release (alpha). Results on open benchmarks: `docs/benchmarks/results/0.1.0.md`.

### Added — M3 Release 0.1

- **Results without Lakeloom** (ADR 0029): built-in `local` export destination
  (`TEXTLOOM_EXPORT_DIR`); facts as CSV and the job report as Markdown next to Turtle and
  JSON-LD; `mark_facts` (human decisions on facts, kept across jobs); `deliver_candidates_locally`
  (accepted vocabulary as a SKOS/Turtle ontology patch and local synonyms); the guide asks
  whether results go to Lakeloom or stay local (G16, option `deliver_to`); prompts
  `review_facts` and `deliver_results` (FR-VAL-04, FR-OUT-08..10).
- **Multilingual extraction** (ADR 0028): language identification per paragraph for ~90
  languages (py3langid); labels in the text's language for matching and relation cues;
  GLiNER word splitting for scripts with combining marks and without spaces; CLDR month names;
  `survey_languages`; guide signal G15; `textloom bench redfm` on natively written text in ten
  languages (FR-EXT-11, FR-ONT-06).
- **Quality work** on the hybrid pipeline: per-relation error analysis and pipeline funnel
  (`evaluation/analysis.py`, `evaluation/funnel.py`); opt-in soft domain/range
  (`domain_range: soft`, ADR 0022); light reference resolution (ADR 0023); relation cue
  words across word families; typed adjudication of unlinked pairs (`adjudicate_pairs: typed`,
  ADR 0024).
- **Format-loss test**: `textloom bench format-loss` renders benchmark sentences as PDF and
  DOCX layouts and reports the F1 drop against text (FR-EVAL-04, ADR 0025).
- **OpenTelemetry traces** (`otel` extra, ADR 0030): spans per tool call, job document
  (continuing the caller's trace), parse, stage, Lakeloom and LLM call (NFR-OPS-01).
- **Candidate quality** (ADR 0030): synonyms only for the whole renamed phrase; generic nouns
  dropped; sentences that read like instructions to an AI yield no candidates and are listed
  in the job report. Guide signal `G6-reload-after-applied`.
- **Security suite** (`tests/unit/test_security.py`): allowlist, quoting of document text in
  every tool, oversized files, licence-blocked models, secrets (NFR-TST-06); CSV cells never
  run as spreadsheet formulas.
- **Container images** (ADR 0026): server, CPU worker (amd64, arm64) and GPU worker (CUDA),
  non-root, SBOM, Trivy scan in CI; `release-images.yml` pushes them to GHCR on a version tag.
- **Publishing**: `release-pypi.yml` publishes `textloom-kg` to PyPI with trusted publishing
  on a version tag.
- **Documentation in the README** (ADR 0027), GitHub issue and pull request templates,
  Dependabot.

### Added — M2 Vocabulary and Lakeloom

- Vocabulary candidates: new terms (C-value), synonyms, hierarchy (Hearst patterns) and
  associations (PMI), with definitional passages and located evidence (FR-CAN-01..05).
- Review marks by a human principal, kept across jobs (`list_candidates`, `mark_candidates`,
  FR-CAN-06); candidates as JSON and CSV (FR-OUT-02).
- `submit_to_lakeloom`: draft proposals in Lakeloom as an agent principal, with provenance in
  each note; never approves; `get_submissions` follows their state (FR-OUT-03..05).
- Guide: stages review, submit and maintain; signals G5, G6, G7 (candidates), G8.
- Pipeline preview on a worker (`preview_extraction` with `mode: pipeline`), per-class
  thresholds, Prometheus metrics (server gauges, worker counters).
- Language packs through the `textloom.languages` entry point (ADR 0017; example pack
  `packs/textloom-lang-pt`).
- Development stack (`deploy/compose`: MinIO, PostgreSQL, Keycloak, Lakeloom) and contract
  tests; CPU-only PyTorch on Linux (ADR 0020).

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

[Unreleased]: https://github.com/elcioabrahao/textloom/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/elcioabrahao/textloom/releases/tag/v0.1.0
