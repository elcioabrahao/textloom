# Text2KGBench — subset `ci` — errors by relation type (M3 item 1, 2026-12-05)

- Dataset: Text2KGBench commit `50a3d255371b8817cdff70fd88459ac82b339cfe` (Wikidata-TekGen and DBpedia-WebNLG test sets). DBpedia-WebNLG derives from WebNLG 3.0 (CC BY-NC-SA 4.0, non-commercial); TekGen from CC BY-SA 2.0. Data not redistributed (ADR 0012).
- Metrics: re-implementation of Text2KGBench `run_eval.py` (ADR 0013). Averages per ontology, then the mean over ontologies.
- Hardware: CPU only (Apple silicon laptop). Seconds are wall-clock per sentence and include network latency for the systems that call a hosted model. LLM cost is the cost OpenRouter reports per call (`usage.cost`), or the provider's published price (Jev: US$0.042 per million input tokens, output free).
- `llm-only` uses a strict JSON schema; the Jev adjudicator returns typed answers (a Noul gate plus a Choice over the extractors' candidates).

| System | P | R | F1 | F1 stdev (runs) | Conformance | Subj. halluc. | Obj. halluc. | Seconds / 1000 sent. | p95 s / sent. | LLM $ / 1000 sent. |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rules | 0.057 | 0.044 | 0.047 | 0.000 (1) | 1.000 | 0.003 | 0.003 | 5.13 | 0.0086 | — |
| hybrid | 0.106 | 0.097 | 0.093 | 0.000 (1) | 1.000 | 0.000 | 0.005 | 138.21 | 0.2014 | — |
| llm-only | 0.447 | 0.401 | 0.413 | 0.000 (1) | 0.998 | 0.071 | 0.110 | 987.01 | 1.8422 | 0.0506 |

## Configuration

- hybrid: `['parse', 'linguistic', 'mentions_lexical', 'mentions_gliner', 'linking', 'values', 'relations', 'validation']`
- rules: `['linguistic', 'mentions_lexical', 'mentions_ner', 'linking', 'values', 'relations', 'validation']`
- Model for llm-only: `deepseek/deepseek-v4-flash` (served by DeepInfra).


## Errors by relation type

Counts follow the Text2KGBench metric (micro-averaged here, so they differ from the per-ontology means above). Relations are grouped by label across ontologies.

### Totals by property kind

| System | Kind | Gold | Predicted | Correct | P | R | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hybrid | datatype | 105 | 74 | 7 | 0.095 | 0.067 | 0.078 |
| hybrid | object | 410 | 212 | 40 | 0.189 | 0.098 | 0.129 |
| llm-only | datatype | 105 | 104 | 40 | 0.385 | 0.381 | 0.383 |
| llm-only | object | 410 | 349 | 153 | 0.438 | 0.373 | 0.403 |
| rules | datatype | 105 | 25 | 5 | 0.200 | 0.048 | 0.077 |
| rules | object | 410 | 71 | 10 | 0.141 | 0.024 | 0.042 |

### Why gold triples are missed

| System | missed | wrong_relation | inverted | subject_boundary | subject_value | object_boundary | object_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hybrid | 381 | 20 | 0 | 20 | 23 | 15 | 9 |
| llm-only | 100 | 30 | 4 | 43 | 37 | 55 | 53 |
| rules | 465 | 15 | 0 | 3 | 7 | 2 | 8 |

## Where `hybrid` loses

Relations where another system finds more gold triples than `hybrid`, by triples lost. 66 relation(s); the top 20 are shown.

| Relation | Kind | Gold | hybrid correct | Best other | Lost | hybrid F1 | Best F1 | Main error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| club | object | 24 | 4 | 14 (llm-only) | 10 | 0.250 | 0.700 | missed (15) |
| birthPlace | object | 9 | 0 | 9 (llm-only) | 9 | 0.000 | 1.000 | missed (9) |
| almaMater | object | 11 | 0 | 6 (llm-only) | 6 | 0.000 | 0.545 | missed (10) |
| composer | object | 11 | 0 | 5 (llm-only) | 5 | 0.000 | 0.400 | missed (6) |
| ethnic group | object | 7 | 2 | 7 (llm-only) | 5 | 0.364 | 1.000 | missed (4) |
| stylisticOrigin | object | 5 | 0 | 5 (llm-only) | 5 | 0.000 | 1.000 | missed (5) |
| LCCN number | datatype | 5 | 0 | 4 (llm-only) | 4 | 0.000 | 0.800 | missed (5) |
| affiliation | object | 7 | 0 | 4 (llm-only) | 4 | 0.000 | 0.533 | missed (7) |
| head of state | object | 6 | 0 | 4 (llm-only) | 4 | 0.000 | 0.800 | missed (6) |
| orbitalPeriod | datatype | 4 | 0 | 4 (llm-only) | 4 | 0.000 | 1.000 | subject_boundary (3) |
| site of astronomical discovery | object | 7 | 1 | 5 (llm-only) | 4 | 0.182 | 0.714 | missed (5) |
| deathPlace | object | 3 | 0 | 3 (llm-only) | 3 | 0.000 | 1.000 | missed (3) |
| developer | object | 8 | 1 | 4 (llm-only) | 3 | 0.167 | 0.500 | missed (6) |
| director | object | 9 | 1 | 4 (llm-only) | 3 | 0.154 | 0.421 | missed (7) |
| epoch | datatype | 5 | 0 | 3 (llm-only) | 3 | 0.000 | 0.600 | missed (5) |
| foundationPlace | object | 7 | 0 | 3 (llm-only) | 3 | 0.000 | 0.600 | wrong_relation (4) |
| foundingDate | datatype | 4 | 0 | 3 (llm-only) | 3 | 0.000 | 0.750 | missed (4) |
| genre | object | 12 | 3 | 6 (llm-only) | 3 | 0.353 | 0.571 | missed (9) |
| illustrator | object | 7 | 0 | 3 (llm-only) | 3 | 0.000 | 0.429 | missed (7) |
| instrument | object | 5 | 0 | 3 (llm-only) | 3 | 0.000 | 0.750 | missed (5) |

### Most confused relations (`hybrid`)

| Gold relation | Predicted instead | Count |
| --- | --- | --- |
| composer | producer | 5 |
| club | currentclub | 3 |
| foundationPlace | city | 3 |
| lyrics by | producer | 3 |
| location | capital | 2 |
| selectedByNasa | competeIn | 2 |
| foundationPlace | country | 1 |
| youthclub | club | 1 |

## Findings (input to M3 items 2 and 3)

1. **Recall is the gap, not precision or conformance.** Hybrid gets 47 of 515 gold triples
   (llm-only 193). Of the 468 it misses, **381 (81 %) are `missed`**: no prediction shares
   the subject and relation, or the relation and object. The pipeline is not proposing the
   pair at all. Whether the entity mentions were found and the relation stage dropped them,
   or the mentions were never found, cannot be told from the output triples: item 2 starts
   by instrumenting the stages (mention recall against gold subjects and objects, then
   relation candidates per pair).
2. **Datatype properties** are the weakest kind: hybrid 7 of 105 (F1 0.078) against
   llm-only 40 (0.383). Identifiers and numbers (`LCCN number`, `orbitalPeriod`, `epoch`,
   `foundingDate`) are lost outright.
3. **Relation choice among same-typed candidates** shows up as expected from M1:
   composer → producer (5), lyrics by → producer (3), club → currentclub (3),
   foundationPlace → city/country (4). These are fixable with cues from the text
   (verbs, prepositions) and the property labels.
4. **Boundaries and value forms** hurt both systems: llm-only loses 188 of its 322 misses to
   subject/object boundary or value form (e.g. gold `(19255)_1994_VK8` vs `1994 VK8`, gold
   dates and numbers in a fixed form). Normalising to the gold's form helps both and is
   cheap.
5. Cost and safety hold: hybrid has conformance 1.000 and subject hallucination 0.000 at
   138 CPU-seconds per 1,000 sentences; llm-only costs US$0.05 per 1,000 sentences through
   OpenRouter, with conformance 0.998 and 7–11 % hallucination.

Error samples quote benchmark sentences and are left out of this committed report
(`textloom bench --samples` prints them locally; ADR 0012).
