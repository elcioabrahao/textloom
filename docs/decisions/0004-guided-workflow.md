# 0004. Guided, step-by-step workflow

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-GDE-01 … FR-GDE-12, NFR-TST-05

## Context

Textloom's users are domain specialists and data people talking to an AI assistant, not NLP
engineers. The work has many steps (connect an ontology, register documents, calibrate, run,
review, submit, keep up to date) and many ways to get stuck. Lakeloom solved the same problem
with `get_next_steps` (`core/next_steps.py`, `server/tools_guide.py`): pure detectors over a
gathered state, deterministic ranking, steps in business language that name a tool to call
only after the user agrees, plus a list of deliverables already available.

## Decision

Reuse Lakeloom's design and vocabulary so users of both tools meet the same pattern:

- **Stages** of a workspace: `setup → calibrate → extract → review → submit → maintain`.
  Detection is a pure function of the gathered state.
- **Signals** G1–G14 (REQUIREMENTS §6.9), each a pure detector returning zero or more `Step`s;
  thresholds configurable.
- **Step** fields and **ranking** identical in spirit to Lakeloom: `tier` first (1 blockers,
  2 flow in progress, 3 changes in sources, 4 quality gaps), then actionable first, then
  `impact × log2(1 + reach) / effort`, then `id`.
- **Deliverables readiness** (`ready`/`partial`/`unavailable`) for facts, candidates CSV,
  coverage report, review summary, benchmark report.
- **Gathering** reads existing state only; a failing source goes to `unavailable` and its
  signals are skipped. `get_next_steps` never writes and never calls suggested tools.
- **Hints everywhere:** each state-changing tool result ends with a one-line `next` hint.
- **Prompts** (`start_here`, `extract_from_corpus`, `review_candidates`, `explain_fact`,
  `send_to_lakeloom`) wrap the guide into conversations and always ask before side effects.
- **Cross-tool pointers:** when the problem is in the ontology (signal G11), the step points
  to Lakeloom's own `get_next_steps` instead of duplicating its logic.

Code layout mirrors Lakeloom: `core/next_steps.py` (pure: `WorkspaceState`, `Step`,
`detect_stage`, detectors, `next_steps`, `deliverables`) and `server/tools_guide.py`
(gathering + MCP tool).

## Consequences

- Every new feature must decide whether it adds a signal; reviewers check it.
- The scripted-agent E2E test (NFR-TST-05) follows only guide suggestions, which keeps the
  guide complete.
- Shared design with Lakeloom; a shared library MAY be extracted later if both stay aligned.
