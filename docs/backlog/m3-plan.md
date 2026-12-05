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

## Decisions (owner, 2026-12-05; ADR 0021)

1. **LettrIA data:** the owner asks the authors; meanwhile the criterion is measured on
   Text2KGBench DBpedia-WebNLG (download only), stated in every report. Item 4 waits for the
   data.
2. **Criterion:** if hybrid F1 stays below llm-only, publishing the per-relation-type loss
   report and the adjudicator evaluation meets the gate.
3. **Baseline:** DeepSeek V4 Flash through OpenRouter, as in M1.
4. **Publishing:** PyPI `textloom-kg`, GHCR images, GitHub Pages docs; each step confirmed
   with the owner when it happens.

## Progress

| # | Status |
| --- | --- |
| 1 | **Done (2026-12-05).** `evaluation/analysis.py`: per-relation P/R/F1 as the metric counts, totals by property kind, one error class per missed gold triple, confusion pairs, "where hybrid loses" ranked by triples lost; in the bench report and JSON (with predictions, for comparisons without new LLM runs). Error samples quote benchmark text and are opt-in (`--samples`). Results: `docs/benchmarks/results/2026-12-05-ci-relations.md`. Main finding: 81 % of hybrid's misses are pairs never proposed, so item 2 starts by instrumenting mention recall vs relation candidates. |
| 2 | **Done (2026-12-05); results in `docs/benchmarks/results/2026-12-05-ci-item2.md`.** Pipeline funnel (`evaluation/funnel.py`, in the bench report): the first stage that lost each gold triple. CI subset, hybrid, 516 gold triples: subject not found 7 %, object not found 7 %, **no candidate for the pair 49 %**, other relation 13 %, dropped after candidate 1 %, fact in another surface form 13 %, correct 9 %. Diagnosis of the 252 pairs without a candidate (local script, 2026-12-05): 119 mention types do not fit the gold relation's domain/range, 61 relex proposed the gold relation and the domain/range check dropped it, 37 types fit but relex was silent, 15 untyped, 17 other relation, 3 alignment. Many gold triples break their own ontology's domain/range (DBpedia-WebNLG; the defect LettrIA says it fixes), others show our typing gaps (no Politician ⊑ Person, GLiNER "author"/"president" instead of "human"). Surface-form misses include a harness bug (dates written as the day only). |
| 2a | **Done (2026-12-05).** Owner chose strict by default plus an opt-in soft mode (ADR 0022): `domain_range: soft` keeps model-proposed relations whose types do not fit and sends their facts to `needs_review`; harness system `hybrid-soft` and a domain/range violation column. Literal fixes found on the way (FR-EXT-05): years written as `1988`, not `1988.0` (also invalid RDF before); a bare day number is no longer bound to an `xsd:date` property (rejected, `datatype:` rule); a year for a date property becomes an `xsd:gYear` literal; the harness writes dates whole. CI subset: hybrid F1 0.094 (47 correct), **hybrid-soft 0.179 (90 correct)**, 36.7 % of hybrid-soft's triples flagged out of domain/range; conformance 1.000 both; regression gate passes. |
| 2b | **Done (2026-12-05): typing measured, joint typing not built.** For the 217 type-mismatch pairs, GLiNER (all labels, multi-label, threshold 0.2) scores no label that fits the gold domain/range in 202; 7 at ≥ 0.5, 8 between 0.2 and 0.5. The entities are typed correctly (Perth is a city); the gold relation's declared domain is what does not fit, so these are benchmark-ontology issues (ADR 0022), not typing errors, and joint typing would rescue ≤ 15 triples. The benchmark ontologies declare no class hierarchy, so none is added. Fixed on the way: GLiNER-relex saw only the first 25 class labels alphabetically; domain/range classes now come first (no change on the CI subset). |
| 2c | **Done (2026-12-05).** Light reference resolution (ADR 0023): proper nouns + class word make a named mention; covered spans take the longer name; class words take a nearby named mention of their class; pronouns (language pack) take an antecedent; capitalised articles inside a sentence stay in titles. Of 122 span/value misses in hybrid-soft, 68 had a gold form absent from the text (not pursued). CI subset: hybrid 0.107 (51 correct), hybrid-soft 0.207 (102 correct); regression gate passes. |
| 2d | **Done (2026-12-05).** Relation choice: of 37 pairs with only another relation (hybrid-soft), GLiNER-relex never scores the gold relation in 32, even at threshold 0.05, so thresholds cannot help. Cue rules now match word families through a new language-pack field `derivational_suffixes` (English list; "composed" ~ `composer`); empty means exact match. Keeping only the best relex relation per pair was measured and dropped (margin 0 loses recall, 0.1 is neutral; 8.6 % of gold triples share their pair with another relation). CI subset: rules 0.060, hybrid 0.111, hybrid-soft 0.209. `ci-baseline.json` raised to rules 0.060, hybrid 0.111 (keys the gate reads only; no predictions). |
| 3 | **Done (2026-12-05); `docs/benchmarks/results/2026-12-05-ci-adjudicator.md`.** ADR 0024: `adjudicate_pairs: typed` asks about unlinked mention pairs with type-fitting ontology properties as options (facts stay in review); document text now only in the passage (NFR-SEC-05). CI subset: candidates mode raises precision only (Jev 0.114, DeepSeek 0.107); typed mode raises recall (soft+typed Jev R 0.247, best of any Textloom system) but F1 0.200 < hybrid-soft 0.209, at US$0.22 per 1,000 sentences, 4× llm-only. On the 15 relations hybrid loses most (131 gold): hybrid 11, +adjudicator 11, hybrid-soft 31, soft+typed 40, llm-only 83. Jev beats DeepSeek as adjudicator. Recommended configuration unchanged (strict, no adjudicator); soft is the recall option. |
| 5 | **Done (2026-12-05); `docs/benchmarks/results/2026-12-05-ci-format-loss.md`.** ADR 0025: `textloom bench format-loss` renders each ontology's CI sentences as one document (title, paragraphs of three) in `txt` and PDF/DOCX `1col`, `2col`, `headers`, `table`; parses with the normal parse stage; attributes facts back to benchmark sentences through every piece of evidence; scores with the per-sentence metric. Every layout keeps every sentence whole; columns and DOCX headers cost nothing. Hybrid ΔF1: PDF table −0.002, **DOCX table −0.014** (Docling exports it as one Markdown unit and spaCy segments sentences across cells); hybrid-soft DOCX table −0.015. PDF running headers/footers reach the body text with the native pipeline (a few facts read in them). Follow-ups: per-cell sentence segmentation in tables; PDF furniture removal. Found on the way: a fact stated in two sentences is one fact with two pieces of evidence, so attribution uses every piece. |
| 6 | **Done (2026-12-05).** `tests/unit/test_security.py` (16 tests, end to end through the MCP tools): URIs outside the allowlist refused by `register_corpus` (other schemes, traversal, encoded traversal, symlink out of the bucket) and `preview_extraction`; export destinations and ontology sources are names, never URLs (NFR-SEC-06); a prompt-injection document run through a job, then every tool, templated resource and prompt swept: document text only inside quote wrappers and tagged Markdown lines; an oversized file is classified from its listed size and never read, the job processes the rest; a licence-blocked model is never downloaded or loaded and its job reports `licence_blocked`; secrets (Lakeloom client secret, OpenRouter key file) never in tool output, resources, errors or logs; every write audited with its principal and without document text. **Fixed (found by the sweep):** document headings (`section_path`) in `preview_extraction` were unquoted; candidate labels in the `list_candidates` Markdown were unquoted; the `candidates.json` resource returned labels and passages raw (the exported file stays raw, FR-OUT-02); text literals in fact views and `list_facts` lines are now quoted. New helper `md_inline` (JSON string tagged `⚠ untrusted` on the same line). |

