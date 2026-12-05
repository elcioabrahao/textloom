# M3 Release 0.1 — plan

- Date: 2026-12-05
- Scope: REQUIREMENTS.md §13, row M3, plus the items M1 and M2 deferred to M3.

## Exit gate

The v1 success criterion (REQUIREMENTS.md §13) is met **and published**: on
Text2KGBench-LettrIA, in the same harness, hybrid F1 ≥ best llm-only F1, ontology conformance
> 99 %, hallucination below llm-only, cost per sentence ≥ 10× lower without the adjudicator.
If F1 is lower, the report shows by relation type where it loses, and the adjudicator
configuration is evaluated against that.

## Facts verified before planning (2026-12-05)

| Item | Finding | Consequence |
| --- | --- | --- |
| Where we stand (M1, Text2KGBench CI subset, 203 sentences) | hybrid F1 0.093, hybrid+Jev 0.097, llm-only (DeepSeek V4 Flash) 0.429; hybrid conformance 1.000, hallucination ~0 | The F1 half of the criterion is a 4.6× gap. Conformance, hallucination and cost already pass |
| Text2KGBench-LettrIA paper (CEUR Vol-4041, paper 3) | 19 refined DBpedia-WebNLG ontologies, 4,860 sentences, 14,882 triples. Macro F1 over entities, attributes, properties and relations, plus hallucination and domain/range adherence. Best closed 1-shot model: gemini-2.5-pro with entity F1 0.6595 (other per-type F1s 0.88/0.86/0.71). Fine-tuned open models 0.83–0.88. Paper is CC BY 4.0 | Its metrics differ from our M1 metric (triple F1): the adapter must compute the paper's per-type macro F1 as well as ours. "Best llm-only" means the best llm-only system we run in our own harness, as the criterion says, not the paper's numbers |
| LettrIA data | **The paper gives no dataset URL**, and no public release was found (searched 2026-12-05). The source WebNLG corpus is CC BY-NC-SA 4.0 (Text2KGBench Zenodo record) | **Blocker** (Q-6). A download script is only possible once there is somewhere to download from; never commit the data |
| Adjudicator | Exists (`stages/adjudicator.py`): OpenRouter and Jev providers, `ai_adjudicated` provenance, cost recorded (ADR 0015) | Optional adjudicator = evaluate and document it, not build it |
| Images | `deploy/Dockerfile` server and worker targets, non-root, CPU-only PyTorch on Linux, worker 5.2 GB (ADR 0020). No GPU target, no SBOM, no multi-arch build, no image scan in CI | NFR-DEP-01 and NFR-SEC-09 are part done |
| Security tests | Allowlist, prompt-injection quoting and licence blocks are tested in places (`test_allowlist`, `test_mcp_server`, `test_cli_and_registry`); no single NFR-TST-06 suite, no oversized-file test | Collect them and fill the gaps |
| Format-loss test | Described in `docs/benchmarks/README.md`; not built | New `textloom bench format-loss` |
| Docs | `docs/operator-guide.md`, ADRs and backlog only; no site | New docs site |

## Work items (in order)

| # | Item | Requirements |
| --- | --- | --- |
| 1 | **Error analysis by relation type** in the harness: per-relation P/R/F1, per-type macro F1 (entities, attributes, properties, relations), confusion between relations with the same domain and range, and sample errors. This report is also the fallback of the success criterion | FR-EVAL-03, v1 criterion |
| 2 | **Quality work on the hybrid pipeline**, guided by item 1 and measured on the Text2KGBench CI subset after every change (regression gate stays): relation choice among same-typed candidates (verb and preposition cues from the dependency path, property labels and comments), literal and date normalisation in the gold's form, better label prompts for GLiNER, per-class thresholds tuned on the train split only. Each change is kept only if it raises F1 without lowering conformance | v1 criterion, FR-EXT-04, -05 |
| 3 | **Adjudicator evaluation**: hybrid+adjudicator against llm-only on the losing relation types from item 1; cost per sentence and its share of the items; choose-among-options only (FR-EXT-08) | FR-EXT-08, v1 criterion |
| 4 | **Text2KGBench-LettrIA adapter** (download script + converter to OWL, the paper's metrics next to ours). Depends on decision 1 | FR-EVAL-01, Q-6 |
| 5 | **Format-loss test**: `textloom bench format-loss` renders the CI sentences to PDF and DOCX (one/two columns, headers and footers, tables) and reports the F1 drop against TXT | FR-EVAL-04 |
| 6 | **Security test suite** (`tests/unit/test_security.py`): URIs outside the allowlist, injection passages come back quoted in every tool that returns document text, oversized files, licence-blocked models, secrets never in tool output or logs | NFR-TST-06, NFR-SEC-05, -08 |
| 7 | **Container images**: `textloom-worker:gpu` (CUDA, amd64) target; multi-arch CPU worker (amd64, arm64); SBOM attached (BuildKit `--sbom`); image scan in CI | NFR-DEP-01, NFR-SEC-09 |
| 8 | **Docs site** (MkDocs Material, MIT): quick start with compose, the guided workflow, tool reference generated from the MCP schemas, operator guide, Lakeloom integration, benchmarks and ADRs; built in CI | §13 M3 |
| 9 | Deferred from M2: guide signal "your proposals were applied in Lakeloom → reload the ontology"; OpenTelemetry traces; candidate quality (wrong synonym targets, generic nouns, injected text as terms) | FR-GDE-05, NFR-OPS-01, FR-CAN-01/-02 |
| 10 | **Release 0.1**: full benchmark run, `docs/benchmarks/results/0.1.0.md` with configuration, model revisions and licences; CHANGELOG; tag `v0.1.0`; PyPI `textloom-kg`; images on GHCR; docs site published. Every publishing step is confirmed with the owner first | §13 M3, ADR 0009 |

Items 1–3 are the critical path and the main risk: the M1 gap is large, and a zero-shot
pipeline may not reach llm-only F1. Items 5–8 do not depend on them and can be done while
benchmark runs go.

## Decisions needing the owner

1. **LettrIA data.** No public release found. Options: (a) ask the authors (EURECOM /
   Lettria) for the data and its licence; (b) until it arrives, measure the criterion on
   Text2KGBench DBpedia-WebNLG (the source LettrIA refines; data CC BY-NC-SA 4.0, download
   only) and state that in the report; (c) both.
2. **Reading of the criterion.** If, after items 2–3, hybrid F1 is still below llm-only, is the
   gate met by publishing the per-relation-type loss report and the adjudicator evaluation
   (the criterion's own fallback clause), or does M3 stay open?
3. **Which llm-only baseline counts as "best".** M1 used DeepSeek V4 Flash through OpenRouter.
   Stronger models raise the bar and the cost of every run.
4. **Publishing.** PyPI (`textloom-kg`), GHCR images, docs host (GitHub Pages?) and the GPU image
   build (it cannot be tested on this Mac; CI only).
