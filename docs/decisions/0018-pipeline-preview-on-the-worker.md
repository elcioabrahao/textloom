# 0018. Pipeline preview runs on the worker

- Status: accepted
- Date: 2026-12-05
- Requirements: §4.3 step 2, FR-GDE-05 (G10), FR-AGT-03, FR-AGT-05, TC-12
- Amends: [0007](0007-m0-preview-is-lexical.md)

## Context

ADR 0007 made the M0 preview lexical and promised that the configured pipeline would replace
it. The pipeline loads spaCy, GLiNER and sometimes an LLM; `textloom serve` must not import
torch (TC-12), so the server cannot run it.

## Decision

- `preview_extraction` keeps the lexical mode as the default (instant, free) and gains
  `mode: pipeline`. The pipeline mode runs the workspace's preset (same `pipeline_spec` as
  jobs, so the same thresholds and overrides) on at most 10 documents or one passage.
- It is a **queued worker task**, not a job: a `previews` row with `mode=pipeline`,
  `status=queued|running|done|failed`, the request, and a bounded result (≤ 50 facts and ≤ 30
  candidate occurrences per document, with their evidence). No facts, candidates or job rows
  are written, so a preview never shows up in review, export or submission.
- The worker runs queued previews **before** claiming job items: previews are short and a
  user is waiting. At most 3 previews may wait per workspace.
- Because it loads models and may call an LLM, the pipeline mode uses the two-call confirm
  (FR-AGT-03) and needs `textloom:run`; the lexical mode stays a read-scope tool.
- New read-only tool `get_preview` returns the status and result, with document text quoted
  as untrusted data. `current` says whether the preview still matches the workspace's
  profile and pipeline hashes.
- G10 counts only **finished** previews (`status=done`); a queued pipeline preview does not
  satisfy calibration.

## Consequences

- Calibration can show real facts and candidates before a full run, without making the
  server heavy.
- Previews need a running worker; until one picks it up the preview stays `queued`, which
  `get_preview` says. A guide signal for a preview stuck in the queue is not added yet.
