# M1 Extraction — plan

- Date: 2026-11-29
- Scope: REQUIREMENTS.md §13, row M1. Builds on M0 (see `m0-deferred.md`).

## Exit gate

1. Text2KGBench runs end to end with all four baselines (llm-only, rules, hybrid,
   hybrid+adjudicator) through the normal pipeline (FR-EVAL-01, -02, -03).
2. Results committed to `docs/benchmarks/results/` (numbers only; no data, ADR 0003).
3. The scripted agent runs an extraction job by following the guide (NFR-TST-05).

## Facts verified before planning (2026-11-29)

| Item | Finding | Consequence |
| --- | --- | --- |
| `urchade/gliner_multi-v2.1` | Apache-2.0, rev `443d26d6…` | Default zero-shot mention model (en + pt) |
| `knowledgator/gliner-relex-base-v1.0` / `-large-v1.0` | Apache-2.0 on the card; loaded by `gliner.GLiNER`, `inference(..., relations=..., return_relations=True)` | Q-2 resolved: relex is the zero-shot relation model. New ADR supersedes the "not confirmed" row of ADR 0003 |
| `fastino/gliner2-*` | Apache-2.0 | Fallback only; not needed if relex works with the installed `gliner` |
| `jackboyla/glirel-large-v0` | no licence metadata on the card (ADR 0003: CC BY-NC-SA) | Stays out |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Apache-2.0 | Embedding similarity in linking |
| `spacy/en_core_web_sm` | MIT | Default English pipeline |
| `spacy/pt_core_news_sm` | **CC BY-SA 4.0** | Not in the default licence list: opt-in. Default for Portuguese is `spacy.blank("pt")` (tokens and sentences, no lemmas). ADR |
| Text2KGBench | code Apache-2.0, data CC BY 4.0, **DBpedia-WebNLG part derived from WebNLG 3.0 (CC BY-NC-SA 4.0)** | Download by script only; reports label the data provenance. ADR |
| Text2KGBench metrics (`src/evaluation/run_eval.py`) | per-sentence set match after lowercasing and removing spaces/underscores; OC on relation labels; SH/OH by stemmed substring | Re-implemented to the same definitions, tested against hand-computed cases |

## Work items (in order)

| # | Item | Requirements |
| --- | --- | --- |
| 1 | Register models (registry, `THIRD_PARTY.md`), ADRs: relex licence, Portuguese model, Text2KGBench provenance; read the installed `gliner`, `spacy`, `sentence-transformers`, `pyshacl` APIs | FR-LIC-01..03, §0.4 |
| 2 | Pipeline runtime: stage protocol, document context, runner built from the preset (YAML), stage entry points, model loading through the registry | FR-EXT-01, FR-EXT-09 |
| 3 | `linguistic` (spaCy: sentences, tokens, lemmas, noun chunks; language-aware) | FR-ONT-06, TC-9 |
| 4 | `mentions_lexical` (PhraseMatcher on LOWER and LEMMA from the profile) and `mentions_gliner` (labels + definitions) | FR-EXT-02 |
| 5 | `linking`: exact label → lemma → string similarity → embedding similarity | FR-EXT-03 |
| 6 | `values`: numbers, units (inch ↔ mm, ring gauge), dates, bound to datatype properties | FR-EXT-05 |
| 7 | `relations`: rules (dependency patterns, sentence windows) + relex zero-shot; keep only domain/range-valid pairs | FR-EXT-04, FR-EXT-06 |
| 8 | Ensemble scoring and `needs_review` | FR-EXT-07 |
| 9 | `validation`: domain, range, cardinality, disjointness, pySHACL; rejected set with rule | FR-VAL-01..03 |
| 10 | Facts and evidence model; Turtle/JSON-LD with PROV-O and Web Annotation selectors | FR-OUT-01, FR-VAL-03 |
| 11 | Jobs: tables, lease-based queue in the state store, `textloom worker`, per-document resumability, cancel, `only_failed`; two-call confirm with estimate | FR-EXT-10, FR-AGT-03, NFR-DEP-04 |
| 12 | Tools: `start_extraction_job`, `get_job`, `cancel_job`, `list_facts`, `get_evidence`, `export_results`; resources `jobs/{id}/report.md`, `facts.ttl`; `preview_extraction` uses the real pipeline | §7, FR-OUT-06 |
| 13 | Guide: stage `extract` and on; signals G3, G4, G9, G12, G13, G14; facts deliverable; `extract_from_corpus` prompt | FR-GDE-02, -05, -07, -11 |
| 14 | Evaluation harness: fetch script, Text2KGBench adapter (JSON ontology → OWL/SKOS → normal compiler), metrics, four baselines, `textloom bench`, `run_benchmark` / `compare_runs`, CI subset | FR-EVAL-01..03, -06 |
| 15 | Run the benchmark, commit results; scripted-agent job test | Exit gate |

## Out of scope for M1

Candidates and Lakeloom submission (M2), format-loss test and Text2KGBench-LettrIA (M3),
container images (M3). The adjudicator is built only as far as the hybrid+adjudicator
baseline needs (full feature in M3).
