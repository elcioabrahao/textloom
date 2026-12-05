# 0027. Documentation in the README, no docs site

- Status: accepted (owner decision, 2026-12-05)
- Date: 2026-12-05
- Requirements: NFR-OSS-05, §13 M3; supersedes the docs-site parts of ADR 0021 and M3 item 8

## Context

NFR-OSS-05 and the M3 plan (item 8) called for a MkDocs Material site published on GitHub
Pages. The owner decided against a site: the documentation is the repository's README.

## Decision

- `README.md` is the user and operator documentation: what Textloom is, quick start (stdio
  and the compose stack), the guided workflow and presets, the MCP reference (every tool,
  prompt and resource), running a server (install, images, environment, metrics, languages,
  audit), the configuration file, quality results and development commands.
- `docs/operator-guide.md` is merged into the README and removed.
- `docs/` keeps design records only: ADRs, benchmark method and results, the Lakeloom
  integration contract, milestone plans and deferred work. The README links to them.
- No MkDocs, no GitHub Pages. Release 0.1 (M3 item 10) publishes PyPI and GHCR only.
- A unit test checks that the README's MCP reference lists exactly the tools, prompts and
  resource templates the server exposes, so it cannot drift.

## Consequences

- One place to read and keep current; no docs build in CI.
- The MCP reference is hand-written (one line per tool) instead of generated from the
  schemas; the test catches missing or stale entries, not wording.
