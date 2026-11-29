# M1 — status and deferred items

Recorded 2026-11-29.

## Exit gate status

| Gate | Status |
| --- | --- |
| Text2KGBench runs end to end with all four baselines | **Done.** CI subset (203 sentences): rules, hybrid, hybrid+adjudicator (TypeSafe Jev), llm-only (DeepSeek V4 Flash via OpenRouter), 3 runs for the LLM systems. |
| Results committed to `docs/benchmarks/results/` | **Done.** `0.0.1-ci.md` / `.json` (all systems), `ci-baseline.json` (regression gate). |
| Scripted agent runs a job by following the guide | **Done** (`test_nfr_tst_05_scripted_agent_runs_a_job_by_following_the_guide`). |

## First numbers (CI subset, before tuning; full table in docs/benchmarks/results/0.0.1-ci.md)

| System | P | R | F1 | Conformance | SH | OH | CPU s / 1000 sent. |
| --- | --- | --- | --- | --- | --- | --- | --- |
| rules | 0.057 | 0.044 | 0.047 | 1.000 | 0.003 | 0.003 | 5.6 |
| hybrid | 0.106 | 0.097 | 0.093 | 1.000 | 0.000 | 0.005 | 138 |
| hybrid+adjudicator (Jev) | 0.117 | 0.097 | 0.097 | 1.000 | 0.000 | 0.003 | 444 (incl. network) |
| llm-only (DeepSeek V4 Flash) | 0.471 | 0.415 | 0.429 | 0.998 | 0.191 | 0.197 | 901 (incl. network) |

The zero-shot pipeline is far below the LLM baseline on F1 (0.093 vs 0.429), but has no ontology violations and almost no hallucination.
Main error sources seen in samples: wrong relation among same-typed candidates (director vs
screenwriter), dates normalised differently in the gold ("01 January 2010"), and missed
literal strings. These are the M3 targets for the v1 success criterion.

## Deferred

| Item | Requirement | Pick up in |
| --- | --- | --- |
| Preview with the full pipeline (as a short worker job; the server must not import torch) | §4.3 step 2, TC-12 | M2 |
| Docker compose (MinIO, Keycloak, worker) and contract tests | NFR-DEP-03, NFR-TST-03 | M2 |
| Per-class thresholds from overrides applied in mention stages | FR-ONT-05 | M2 |
| Coreference plugin | FR-EXT-06 (MAY) | later |
| Table cells as value sources | FR-DOC-06 | M3 |
| Quality tuning of the hybrid system (label prompts, relation disambiguation, date normalisation) | v1 success criterion | M3 |
| Prometheus `/metrics` with per-stage metrics | NFR-OPS-01 | M2 |
| Language packs (FR-EXT-11, ADR 0014): `textloom.languages` entry point; move English resources (articles, units, months, plural rules, NER words) into the English pack; move the Portuguese bits out of the core into an example `pt` pack | FR-EXT-11 | M2 |
| Postgres lease test (`UPDATE ... WHERE` is portable; only SQLite is tested) | NFR-DEP-04 | M2 (compose) |
