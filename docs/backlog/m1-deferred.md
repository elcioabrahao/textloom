# M1 — status and deferred items

Recorded 2026-11-29.

## Exit gate status

| Gate | Status |
| --- | --- |
| Text2KGBench runs end to end with all four baselines | **Partial.** `rules` and `hybrid` ran on the CI subset (203 sentences). `llm-only` and `hybrid+adjudicator` are implemented and tested with a fake provider, but no Anthropic credential is available on this machine yet. |
| Results committed to `docs/benchmarks/results/` | **Partial.** `ci-baseline.json` (rules, hybrid) is committed as the regression baseline; the Markdown report with all four systems waits for the LLM runs. |
| Scripted agent runs a job by following the guide | **Done** (`test_nfr_tst_05_scripted_agent_runs_a_job_by_following_the_guide`). |

## First numbers (CI subset, before tuning)

| System | P | R | F1 | Conformance | SH | OH | CPU s / 1000 sent. |
| --- | --- | --- | --- | --- | --- | --- | --- |
| rules | 0.057 | 0.044 | 0.047 | 1.000 | 0.003 | 0.003 | 5.6 |
| hybrid | 0.106 | 0.097 | 0.093 | 1.000 | 0.000 | 0.005 | 142 |

The zero-shot pipeline is far below the published LLM numbers (about 0.65 F1 on LettrIA).
Main error sources seen in samples: wrong relation among same-typed candidates (director vs
screenwriter), dates normalised differently in the gold ("01 January 2010"), and missed
literal strings. These are the M3 targets for the v1 success criterion.

## Deferred

| Item | Requirement | Pick up in |
| --- | --- | --- |
| Run `llm-only` and `hybrid+adjudicator` (3 runs each) and commit the full report | FR-EVAL-02, exit gate | M1 close, once a credential is available |
| Preview with the full pipeline (as a short worker job; the server must not import torch) | §4.3 step 2, TC-12 | M2 |
| Docker compose (MinIO, Keycloak, worker) and contract tests | NFR-DEP-03, NFR-TST-03 | M2 |
| Per-class thresholds from overrides applied in mention stages | FR-ONT-05 | M2 |
| Coreference plugin | FR-EXT-06 (MAY) | later |
| Table cells as value sources | FR-DOC-06 | M3 |
| Quality tuning of the hybrid system (label prompts, relation disambiguation, date normalisation) | v1 success criterion | M3 |
| Prometheus `/metrics` with per-stage metrics | NFR-OPS-01 | M2 |
| Language packs (FR-EXT-11, ADR 0014): `textloom.languages` entry point; move English resources (articles, units, months, plural rules, NER words) into the English pack; move the Portuguese bits out of the core into an example `pt` pack | FR-EXT-11 | M2 |
| Postgres lease test (`UPDATE ... WHERE` is portable; only SQLite is tested) | NFR-DEP-04 | M2 (compose) |
