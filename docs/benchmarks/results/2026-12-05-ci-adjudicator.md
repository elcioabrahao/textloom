# Text2KGBench — subset `ci` — adjudicator evaluation (M3 item 3, 2026-12-05)

- Dataset and metrics as in `2026-12-05-ci-item2.md` (Text2KGBench commit `50a3d255`, CI
  subset, 203 sentences; data not redistributed, ADR 0012). One run per system.
- Adjudicator modes (ADR 0024): `candidates` judges pairs whose best candidate is below 0.7
  among the extractors' relations; `typed` also asks about pairs no extractor linked, with
  the ontology's type-fitting properties as options. Facts that rest on the model alone stay
  `needs_review`. Jev = TypeSafe `jev-1.14` through OpenRouter; DeepSeek V4 Flash served by
  DeepInfra through OpenRouter. LLM cost is what OpenRouter reported.

## All configurations

| System | Adjudicator / model | P | R | F1 | Domain/range viol. | Obj. halluc. | LLM $ / 1000 sent. | LLM calls / 1000 sent. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hybrid | — | 0.131 | 0.109 | 0.111 | 0.000 | 0.015 | — | — |
| hybrid-soft | — | 0.241 | 0.205 | 0.209 | 0.381 | 0.021 | — | — |
| hybrid+adjudicator | Jev | 0.142 | 0.109 | 0.114 | 0.000 | 0.013 | 0.0257 | 1399 |
| hybrid+adjudicator | DeepSeek V4 Flash | 0.135 | 0.101 | 0.107 | 0.000 | 0.013 | 0.0396 | 1399 |
| hybrid+adj-typed | Jev | 0.141 | 0.118 | 0.116 | 0.000 | 0.008 | 0.0820 | 3813 |
| hybrid-soft+adj-typed | Jev | 0.191 | 0.247 | 0.200 | 0.650 | 0.020 | 0.2202 | 7956 |
| hybrid-soft+adj-typed | DeepSeek V4 Flash | 0.157 | 0.248 | 0.180 | 0.689 | 0.022 | 0.1962 | 7956 |
| llm-only | DeepSeek V4 Flash | 0.455 | 0.406 | 0.420 | not measured | 0.108 | 0.0502 | 1000 |

## Where hybrid loses (15 relations with the most triples lost to llm-only)

Correct triples per system:

| Relation | Kind | Gold | hybrid | +adjudicator (Jev) | hybrid-soft | soft + typed (Jev) | llm-only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| club | object | 24 | 4 | 4 | 5 | 7 | 13 |
| birthPlace | object | 9 | 0 | 0 | 8 | 8 | 9 |
| almaMater | object | 11 | 0 | 0 | 4 | 4 | 6 |
| composer | object | 11 | 0 | 0 | 2 | 2 | 5 |
| ethnic group | object | 7 | 2 | 2 | 2 | 2 | 7 |
| stylisticOrigin | object | 5 | 0 | 0 | 0 | 0 | 5 |
| genre | object | 12 | 3 | 3 | 4 | 8 | 7 |
| affiliation | object | 7 | 0 | 0 | 0 | 3 | 4 |
| head of state | object | 6 | 0 | 0 | 0 | 0 | 4 |
| LCCN number | datatype | 5 | 0 | 0 | 0 | 0 | 4 |
| epoch | datatype | 5 | 0 | 0 | 0 | 0 | 4 |
| orbitalPeriod | datatype | 4 | 0 | 0 | 0 | 0 | 4 |
| director | object | 9 | 1 | 1 | 3 | 3 | 4 |
| developer | object | 8 | 1 | 1 | 1 | 1 | 4 |
| occupation | object | 8 | 0 | 0 | 2 | 2 | 3 |
| **15 relations** | | 131 | **11** | **11** | **31** | **40** | **83** |

## Findings

1. **Candidates mode raises precision only.** It cannot add a relation no extractor
   proposed: on the 15 relations hybrid loses most, it recovers 0 of the 72 triples lost
   (11 → 11). Jev: F1 0.111 → 0.114 for US$0.026 per 1,000 sentences.
2. **Typed mode raises recall but costs precision.** hybrid-soft+adj-typed (Jev) has the
   highest recall of any Textloom system (0.247) and recovers 9 more triples on those 15
   relations, but precision falls (0.241 → 0.191), so F1 (0.200) stays below hybrid-soft
   without the adjudicator (0.209). In strict mode the typed options rarely contain the gold
   relation (benchmark-ontology mismatch, ADR 0022): 0.116.
3. **Jev beats the generative adjudicator** in both modes (0.114 vs 0.107; 0.200 vs 0.180)
   at similar cost, as ADR 0015 expected.
4. **Typed adjudication costs more than llm-only.** About 8,000 calls per 1,000 sentences
   make it US$0.20–0.22 per 1,000 sentences, four times the llm-only baseline (US$0.05),
   for half its F1. It is not a cost-effective way to close the gap.
5. **What is left is not reachable by choosing.** Relations with no fitting mention pair
   (`stylisticOrigin`, `head of state`), identifiers and measures (`LCCN number`, `epoch`,
   `orbitalPeriod`), and gold forms absent from the text stay at 0 for every Textloom system.

Per the v1 criterion's fallback (ADR 0021), this report and the per-relation loss report are
the evaluation of the adjudicator configuration against the losing relation types. The
recommended configuration stays the default (strict, no adjudicator); `domain_range: soft`
is the recall option, with every out-of-domain fact in review.
