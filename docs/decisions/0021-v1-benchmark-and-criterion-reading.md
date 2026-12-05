# 0021. v1 benchmark data and how the success criterion is read

- Status: accepted
- Date: 2026-12-05
- Requirements: v1 success criterion (§13), FR-EVAL-01, FR-EVAL-03, Q-6

## Context

The v1 criterion is measured on Text2KGBench-LettrIA. Its paper (CEUR Vol-4041, paper 3,
CC BY 4.0) gives no dataset URL, and no public release was found on 2026-12-05. LettrIA
refines the DBpedia-WebNLG part of Text2KGBench, whose WebNLG source is CC BY-NC-SA 4.0.
After M1 the hybrid pipeline is far below llm-only on triple F1 (0.093 vs 0.429 on the CI
subset) while it already passes conformance, hallucination and cost.

## Decision

1. **Data.** The owner asks the LettrIA authors for the data and its licence. Until it
   arrives, the criterion is measured on Text2KGBench **DBpedia-WebNLG** (download script
   only; data never committed), and every report says which benchmark was used. The
   LettrIA adapter is built when the data is available.
2. **Baseline.** "Best llm-only" is the best llm-only system run in our harness:
   DeepSeek V4 Flash through OpenRouter, as in M1. The paper's numbers are quoted for
   context, not used as the bar (different metrics and prompts).
3. **Fallback.** If hybrid F1 stays below llm-only after the quality work, the gate is met
   by publishing the per-relation-type loss report and the adjudicator evaluation (the
   criterion's own fallback clause). F1 parity then becomes a post-0.1 goal.
4. **Publishing.** Release 0.1 goes to PyPI (`textloom-kg`), GHCR (server, worker CPU
   multi-arch, worker GPU) and GitHub Pages (docs). Each publishing step is confirmed with
   the owner when it happens. *Amended 2026-12-05 by ADR 0027: no docs site; the
   documentation is the README.*

## Consequences

- M3 is not blocked on LettrIA; the 0.1 results may be on the proxy benchmark.
- The quality work (M3 items 1–3) has a target but no hard pass/fail; the loss report is a
  required deliverable either way.
- When LettrIA data arrives, the full suite is re-run and the results table updated.
