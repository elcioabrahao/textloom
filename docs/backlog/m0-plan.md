# M0 Foundation — plan

- Date: 2026-11-29
- Scope: REQUIREMENTS.md §13, row M0.

## Exit gate

1. TXT, PDF and DOCX fixtures parse with page and character offsets (FR-DOC-05).
2. The cigars ontology compiles to the same profile hash twice (FR-ONT-03).
3. A scripted agent reaches "create workspace" by following `get_next_steps` (NFR-TST-05, partial).

## Work items (in order)

| # | Item | Requirements |
| --- | --- | --- |
| 1 | Scaffolding: `pyproject.toml` (uv, extras `nlp`, `cloud`, `dev`), ruff, pyright strict, pytest markers, OSS files, CI workflow | TC-1, TC-2, NFR-OSS-01..04 |
| 2 | Settings (pydantic-settings) + YAML config file (buckets, ontology sources, Lakeloom, licences, guide thresholds) | §10, NFR-SEC-06, NFR-SEC-08 |
| 3 | Typed errors with `hint` | FR-AGT-04 |
| 4 | State store: SQLAlchemy 2 + SQLite, Alembic migration, audit log | TC-10, NFR-SEC-08 |
| 5 | Storage layer (fsspec) + allowlist | FR-DOC-01, FR-DOC-02, TC-7 |
| 6 | Corpus registration and refresh: inventory, SHA-256, ETag, media type, size limits | FR-DOC-03, FR-DOC-04, FR-DOC-07, FR-DOC-08 |
| 7 | Parsing: built-in TXT/MD parser, Docling adapter for PDF/DOCX in the `nlp` extra, run in a subprocess with a timeout; `needs_ocr` detection | FR-DOC-03, FR-DOC-05, NFR-SEC-04, TC-12 |
| 8 | Ontology loaders: file, Git (operator-configured repo + tag), Lakeloom (MCP resources, HTTP fallback) | FR-ONT-01, FR-ONT-07 |
| 9 | Profile compiler + guidance-quality report, deterministic hash, workspace overrides | FR-ONT-02..05 |
| 10 | Model registry with licence policy | FR-LIC-01, FR-LIC-02 |
| 11 | Guide skeleton: `core/next_steps.py` (pure), stages `setup`/`calibrate`, signals G1, G2, G10, G11, ranking, deliverables | FR-GDE-01..10 |
| 12 | MCP server (official SDK): `get_server_info`, `get_next_steps`, workspace, ontology, corpus tools, `preview_extraction` (M0: parse + profile lexical match only), `start_here` prompt, resources; OAuth resource-server auth on HTTP | FR-AGT-*, NFR-SEC-01, NFR-SEC-02 |
| 13 | CLI: `serve`, `worker` (stub until M1), `compile-profile`, `parse` | FR-AGT-07 |
| 14 | Fixtures: 15-concept cigars slice, 5 TXT docs + generated PDF/DOCX, gold file | NFR-TST-02 |
| 15 | Tests: compiler determinism (Hypothesis), every signal + ranking, allowlist, parse offsets, MCP conformance, scripted agent | NFR-TST-01, -02, -04, -05 |

## Out of scope for M0 (see M1+)

NLP stages beyond parsing, jobs and workers, facts, candidates, Lakeloom submission, benchmarks,
docker compose, container images.
