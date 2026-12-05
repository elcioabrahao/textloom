# 0024. Adjudicator over typed pairs without candidates

- Status: accepted
- Date: 2026-12-05
- Requirements: FR-EXT-08, NFR-SEC-05, FR-VAL-01, v1 success criterion

## Context

FR-EXT-08 lets an optional LLM adjudicate low-confidence items, "constrained to choose among
options produced by extractors (or none)". The M3 item 3 baseline run showed the adjudicator
raising precision but not recall (CI subset, Jev: hybrid F1 0.111 → 0.114), because it only
sees pairs that already have a candidate. After item 2, the main loss is pairs whose entities
were found but that no extractor linked (30–47 % of gold triples), and in most of them
GLiNER-relex never scores the gold relation.

The ontology profile already produces the options for such a pair: the properties whose
domain and range admit the two mentions' types. The mentions come from the extractors, the
properties from the ontology; the model only picks one or none.

## Decision

- New adjudicator option `adjudicate_pairs`: `candidates` (default, unchanged behaviour) or
  `typed`. In `typed` mode, every pair of mentions in a sentence that no extractor linked is
  asked about, with options = properties whose domain and range fit the types, in both
  directions, plus datatype properties whose domain fits the entity and whose datatype fits
  the value (a number is not a date; a four-digit year can be). With `domain_range: soft`
  (ADR 0022) a property qualifies when at least one side fits.
- A relation found this way gets a score below `review_below`, so its fact is
  `needs_review` and `ai_adjudicated`: the model alone never makes a fact `valid`.
  Validation still applies every rule.
- At most `adjudicate_max_pairs` (default 20) typed pairs per sentence are asked, to bound
  cost.
- NFR-SEC-05, for both modes: the two entities are marked `[[A]]…[[/A]]` and `[[B]]…[[/B]]`
  inside the passage, the only field that carries document text. The question and the
  options contain ontology labels only. (Before, the subject and object texts were in the
  question.)
- The benchmark harness has `hybrid+adj-typed` and `hybrid-soft+adj-typed`.

## Consequences

- The adjudicator can add recall, at the cost of more calls; reports give the cost per 1,000
  sentences and the share of triples that rest on the model alone.
- FR-EXT-08's "options produced by extractors" is read as "mentions found by the extractors,
  relations allowed by the ontology"; the model still cannot invent an entity or a property.
- Off by default: no preset turns `typed` on; a workspace opts in.
