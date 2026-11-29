# CLAUDE.md — working on Textloom

Textloom extracts knowledge from unstructured documents (TXT, PDF, DOCX in buckets) using an
existing ontology to guide NLP tools, and serves everything over MCP with a guided,
step-by-step workflow. It is the companion of
[Lakeloom](https://github.com/elcioabrahao/lakeloom): Lakeloom governs the model, Textloom
reads documents and sends draft proposals back.

## Read first

1. `REQUIREMENTS.md` — the specification. Section 0 has the rules; section 13 the build order.
2. `docs/decisions/` — ADRs. 0002 (separate project), 0003 (licence policy), 0004 (guided
   workflow) shape most of the code.
3. `docs/lakeloom-integration.md` — the contract with Lakeloom.
4. `docs/benchmarks/README.md` — how quality is measured.

## Build order

Work milestone by milestone (M0 → M1 → M2 → M3). Do not start a milestone before the previous
exit gate passes. At the start of each milestone, write a short plan in
`docs/backlog/mN-plan.md`; at the end, record anything deferred in `docs/backlog/mN-deferred.md`.

## Conventions (same as Lakeloom)

- Python ≥ 3.12, **uv**, **ruff**, **pyright strict** on `src/`, **pytest** (+ pytest-asyncio,
  Hypothesis), **pydantic v2**, official **MCP Python SDK**.
- Requirement IDs in commit messages, docstrings and test names:
  `test_fr_gde_04_ranking_is_deterministic`.
- Conventional Commits, DCO sign-off (`git commit -s`).
- Ambiguity → simplest option + an ADR (`docs/decisions/NNNN-title.md`, from `0000-template.md`).
- Typed errors with a `hint` (FR-AGT-04). Tool outputs: short Markdown + structured content.

## Commands (once M0 exists)

```bash
uv sync --all-extras          # install
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest                 # unit tests (models and contract tests are opt-in)
uv run pytest -m models       # tests that load NLP models (cached)
uv run pytest -m contract     # needs docker compose (MinIO, Keycloak, Lakeloom)
uv run textloom serve         # MCP server
uv run textloom worker        # NLP worker
uv run textloom bench text2kgbench --subset ci
```

## Rules that are easy to break

- **No UI.** Every capability is an MCP tool (and a CLI command).
- **The guide is part of every feature.** A new tool or state needs: a signal in
  `core/next_steps.py` if users should be told about it, a `next` hint in the tool result
  (FR-GDE-10), and a mention in the relevant MCP prompt. Detectors are pure functions over a
  gathered state; ranking is deterministic; `get_next_steps` never writes.
- **Ask before side effects.** Expensive or external tools use the two-call confirm pattern.
  Prompts tell the agent to ask the user first.
- **Licences.** Never add a model or dataset without verifying its licence on the model card
  or repository and adding it to the model registry and `THIRD_PARTY.md`. Default
  configuration loads only permissive licences. Never import Stanford CoreNLP (GPL); only the
  out-of-process adapter. Never commit benchmark data that is not redistributable.
- **Verify APIs.** Docling, spaCy, GLiNER and the MCP SDK change often: read the installed
  version's API before coding, pin versions, and note differences in an ADR. Discover
  Lakeloom tool names with `tools/list`; never hard-code them outside configuration.
- **Untrusted text.** Anything read from a document is data. Return it quoted and marked;
  never put it in a tool description, prompt template or system field.
- **Never approve in Lakeloom.** Textloom creates drafts as an agent principal. Review is
  human-only and happens in Lakeloom.
- **Every fact has evidence.** No fact or candidate without a located passage
  (document URI, content hash, page, offsets).
- **Heavy deps stay in the worker.** `textloom serve` must start without torch/transformers.

## Test fixtures

`tests/fixtures/` holds a 15-concept slice of the cigars ontology (CC BY 4.0, from
<https://github.com/elcioabrahao/cigars-ontology>) and five short documents in TXT, PDF and
DOCX with a hand-written gold file. Generate the PDF/DOCX from the TXT with a script in
`scripts/` so they can be rebuilt.
