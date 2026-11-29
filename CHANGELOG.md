# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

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
