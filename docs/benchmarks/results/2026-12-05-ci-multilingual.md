# Multilingual extraction — RED^fm CI subset — 2026-12-05 (M3 item 11, ADR 0028)

- Data: RED^fm revision `eae75dc9` (CC BY-SA 4.0, human-revised triples; the release target)
  for ar, de, en, es, fr, it, zh; **silver** (automatic triples, no target): SRED^fm revision
  `2732d283` for ru and hi (only RED^fm's 32 relations), and uk built by
  `benchmarks/build_uk_silver.py` (Ukrainian Wikipedia intros at pinned revisions and
  Wikidata, 221 passages, 433 triples). All passages are natively written; none is a
  translation. Data not redistributed (ADR 0012); this report holds numbers only.
- Subset `ci`: the first 40 passages of each language with at least one of the 32 relations
  (400 passages).
- Ontology: `benchmarks/ontologies/redfm-wikidata.ttl`. Labels `en`: English labels only;
  `native`: English labels and those of the passage's language (Wikidata labels and aliases).
- Metric: per-passage P/R/F1 over the passage's gold relations, language-agnostic argument
  matching, averaged per language (`evaluation/redfm.py`). Contents differ between languages
  (the Italian passages are mostly "genre: rapper"-like triples about common nouns), so
  compare a language with itself or through the ratio to llm-only on the same passages.
- Hardware: CPU only (Apple silicon laptop).

## F1 by language

| System | Labels | ar | de | en | es | fr | it | zh | ru* | hi* | uk* | Gold mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hybrid, before item 11 | en | 0.038 | 0.199 | 0.225 | 0.156 | 0.097 | 0.018 | 0.016 | 0.155 | 0.000 | — | 0.107 |
| hybrid | en | 0.038 | 0.299 | 0.221 | 0.156 | 0.097 | 0.020 | 0.059 | 0.145 | 0.021 | 0.118 | 0.127 |
| **hybrid (default)** | **native** | 0.038 | **0.300** | 0.221 | **0.157** | **0.128** | 0.020 | **0.059** | 0.146 | **0.042** | 0.118 | **0.132** |
| hybrid, native names to the models | native | 0.020 | 0.104 | 0.221 | 0.121 | 0.079 | 0.013 | 0.000 | 0.030 | 0.000 | 0.075 | 0.080 |
| llm-only (DeepSeek V4 Flash) | — | 0.297 | 0.483 | 0.341 | 0.352 | 0.261 | 0.606 | 0.378 | 0.257 | 0.257 | 0.446 | 0.388 |
| hybrid (default) / llm-only | | 0.13 | 0.62 | 0.65 | 0.45 | 0.49 | 0.03 | 0.16 | 0.57 | 0.16 | 0.26 | 0.34 |

\* silver. "Before item 11" ran the code of commit `197a936` (uk not built yet). The fourth
row was measured before relation cues were separated from model names (its cues are also
native); it is why `label_language` defaults to `english`.

Language detection (share of passages whose detected language is the true one): 1.00 in every
language except zh 0.93 and hi 0.97 (short passages dominated by Latin-script names).

## What changed and what it did

| Change | Effect on the CI subset |
| --- | --- |
| Language identification for ~90 languages, per paragraph (before: en, pt, es only; anything else read as English) | Every passage now gets its own language and pipeline; German, French, Italian, Chinese, Russian, Hindi and Ukrainian were previously read with the English pipeline |
| GLiNER word splitting keeps combining marks and splits scripts without spaces by character | Hindi 0.000 → 0.021 (no Hindi entity could be found before); Chinese 0.016 → 0.059 |
| Relation cue words from labels and aliases in the text's language | French 0.097 → 0.128, Hindi 0.021 → 0.042; no language lower |
| Names for the zero-shot models stay English | Native names lowered every language (German 0.299 → 0.104, Chinese 0.059 → 0.000) |
| German, Spanish, French... no longer read with the English spaCy model | German 0.199 → 0.299 |

English is 0.225 → 0.221 here (one or two triples; English Wikidata aliases now add cue
words). On the Text2KGBench CI subset English is unchanged: rules 0.060, hybrid 0.111,
hybrid-soft 0.209 (regression gate).

## Reading

- The hybrid pipeline now works in every measured language and script, at 13–65 % of the
  llm-only F1 on the same passages (gold mean 0.132 vs 0.388). The gap is the one already
  known in English (relations no extractor proposes, ADR 0022/0024), not a language effect:
  German, Spanish, French and Russian sit at the English ratio or close to it.
- Arabic (0.13 of llm-only), Chinese (0.16), Hindi (0.16) and Italian (0.03) are the weakest.
  Italian is a content effect (concept-valued relations); Arabic, Chinese and Hindi are read
  without a language pack (no lemmas, no NER, no noun chunks) and are where packs would help.
- Thai and other scripts without spaces besides Chinese and Japanese are tokenised, but the
  zero-shot model found nothing in a direct check on Thai; not measured here (no dataset).
- Cost and latency of the hybrid pipeline do not depend on the language beyond text length.
