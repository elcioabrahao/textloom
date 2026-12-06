# Benchmarks and evaluation

Textloom's claim is measurable: a hybrid, ontology-guided pipeline beats LLM-only extraction
on precision and ontology conformance, at much lower cost. This folder holds the protocol and
the committed results (numbers only; no data that is not redistributable, ADR 0003).

## Datasets

| Benchmark | Measures | Licence | Use | Fetch |
| --- | --- | --- | --- | --- |
| [Text2KGBench](https://github.com/cenguix/Text2KGBench) — Wikidata-TekGen (10 ontologies, 13,474 sentences) and DBpedia-WebNLG (19 ontologies, 4,860 sentences) | Ontology-guided triple extraction, conformance, hallucination | CC BY 4.0 | Primary (M1) | `benchmarks/fetch_text2kgbench.py` |
| [Text2KGBench-LettrIA](https://ceur-ws.org/Vol-4041/paper3.pdf) — refined DBpedia-WebNLG, 19 refined ontologies | Same, cleaner gold; published LLM baselines (≈0.65 F1 for the best LLMs reported) | Confirm | Primary (M3) | script, after licence check |
| [Re-DocRED](https://github.com/tonytan48/Re-DocRED) | Document-level relations | Confirm | Secondary | script |
| [ACTER](https://github.com/AylaRT/ACTER) | Term extraction (vocabulary candidates) | CC BY-NC-SA | Local only | script |
| Cigars corpus (to build) | End-to-end on a real curated ontology, PDF/DOCX | Source texts CC BY-SA or public domain; annotations CC BY 4.0 | Domain check (M2) | committed if licences allow |

## Systems compared (same harness, same sentences)

1. **llm-only** — ontology + sentence in a prompt, as in Text2KGBench's baseline method.
2. **rules** — lexical patterns and dependency rules compiled from the ontology.
3. **hybrid** — the `balanced` preset.
4. **hybrid+adjudicator** — `balanced+adjudicator`.

Benchmark ontologies are converted to OWL/SKOS and go through the normal profile compiler, so
the harness tests the real pipeline, not a special path.

## Metrics

- Triple precision, recall, F1 (exact and relaxed match, as defined by each benchmark).
- Ontology conformance (share of triples whose relation and types are in the ontology).
- Hallucination of subject, relation and object (Text2KGBench definitions).
- Cost per 1,000 sentences (compute time; tokens for LLM systems), p95 latency per sentence.
- Run-to-run variance over 3 runs.

## Format-loss test

Text2KGBench is plain text. `textloom bench format-loss` renders the same sentences into PDF
and DOCX with several layouts (one and two columns, headers/footers, tables) and reports the
F1 drop versus TXT. This tests parsing without a second gold standard (ADR 0025).

```bash
uv run textloom bench format-loss --subset ci              # rules and hybrid, all layouts
uv run textloom bench format-loss --systems hybrid --layouts pdf-2col,docx-table
```

Each ontology's sentences become one document (a title, paragraphs of three sentences);
each rendering is parsed by the normal parse stage and run through the same pipeline system.
Facts are attributed back to benchmark sentences through their evidence, then scored with the
per-sentence metric. The report gives P/R/F1, the drop against the `txt` rendering, the share
of sentences that reach the parsed text whole, and facts that match no sentence (for example
read in a running header). LLM systems are not run: the test is about parsing.

## Multilingual benchmark (ADR 0028)

`textloom bench redfm` measures extraction from natively written text in ten languages, never
translations: RED^fm (human-revised; ar, de, en, es, fr, it, zh — the release target), SRED^fm
for ru and hi, and a Ukrainian set built from Ukrainian Wikipedia and Wikidata with SRED^fm's
method (`benchmarks/build_uk_silver.py`); the last three are **silver** and reported without
a target. One ontology (`benchmarks/ontologies/redfm-wikidata.ttl`, RED^fm's 32 Wikidata
properties with Wikidata labels in the ten languages) serves every language; `--labels en`
keeps only English labels, `native` adds the passage's language, `all` keeps every language.
Arguments are matched without language rules; compare languages through the ratio to
llm-only on the same passages, since contents differ. Results:
[2026-12-05-ci-multilingual.md](results/2026-12-05-ci-multilingual.md).

## Cigars corpus

- 30–50 openly licensed texts about cigars, tobacco and growing regions, converted to PDF and
  DOCX.
- Annotated with the cigars ontology v2.1.0 (283 concepts, 6 datatype properties).
- A 20 % sample annotated by two people to report agreement.
- Optional experiment: run the AWS Context Ontology Accelerator's document path on the same
  corpus (needs an AWS account) and compare.

## CI and releases

- `--subset ci`: ~200 sentences, runs on every PR, fails on an F1 drop above 2 points.
- Full suite per release; results in `docs/benchmarks/results/<version>.md` with the
  pipeline configuration, model revisions and licences used.

## v1 success criterion

On Text2KGBench-LettrIA: hybrid F1 ≥ best llm-only F1 in the same harness, conformance
> 99 %, hallucination below llm-only, cost per sentence ≥ 10× lower without the adjudicator.

## Results

- [`results/0.0.1-ci.md`](results/0.0.1-ci.md): M1, Text2KGBench CI subset (203 sentences),
  all four systems. `llm-only` uses DeepSeek V4 Flash through OpenRouter. The adjudicator is
  TypeSafe Jev (ADR 0015).
- [`results/0.1.0.md`](results/0.1.0.md): release 0.1.0, full Text2KGBench (6,076
  sentences) and full RED^fm, with a comparison against published systems on the same
  benchmarks. Detail: [`results/0.1.0-text2kgbench.md`](results/0.1.0-text2kgbench.md),
  [`results/0.1.0-redfm.md`](results/0.1.0-redfm.md).
- [`results/ci-baseline.json`](results/ci-baseline.json): F1 baseline of the deterministic
  systems for the CI regression gate (fails on a drop above 2 points).
