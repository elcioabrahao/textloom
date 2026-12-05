# 0022. Opt-in soft domain/range mode

- Status: accepted
- Date: 2026-12-05
- Requirements: FR-EXT-04, FR-VAL-01, FR-EVAL-03, v1 success criterion

## Context

FR-EXT-04 keeps only relations whose subject and object types satisfy the property's domain
and range. The M3 item 2 funnel showed that, on the Text2KGBench CI subset, 49 % of the gold
triples the hybrid pipeline misses get no relation candidate although both entities were
found; for 180 of those 252 pairs the mention types do not fit the gold relation's
domain/range, and in 61 GLiNER-relex had proposed the gold relation before the check dropped
it. Many such gold triples break their own ontology (e.g. `country` with domain Building on
"Perth ... Australia"), the defect Text2KGBench-LettrIA says it fixes. The llm-only baseline
does not check types, so it keeps them.

## Decision

The owner chose to keep strict as the default and add an opt-in mode (2026-12-05):

- Pipeline option `domain_range`: `strict` (default) or `soft`; any other value is a
  `validation_error`.
- In `soft` mode the relations stage keeps a relation **proposed by a model** (GLiNER-relex)
  even when the mention types do not fit. The cue rules and the type-signature rule stay
  strict, because they use the types to choose the relation and its direction.
- Validation sends a fact that breaks domain or range to `needs_review` with the rule in
  `violated_rule` (`domain:<property>` or `range:<property>`). It is never `valid`. Every
  other rule (cardinality, datatype, disjointness, SHACL) still rejects.
- The benchmark harness has a `hybrid-soft` system (the `balanced` preset with
  `domain_range: soft`) and reports, for pipeline systems, the share of output triples whose
  fact breaks domain/range, next to Text2KGBench's conformance (which only checks that the
  relation is in the ontology).

## Consequences

- The default behaviour and the ontology-conformance promise are unchanged.
- Reports show hybrid strict and hybrid soft side by side, so the part of the F1 gap that
  comes from the benchmark's ontology is visible, and the cost of soft mode is measured.
- A workspace can opt in (`options.domain_range: soft`); reviewers see the violated rule on
  each fact. FR-EXT-04 is amended by this ADR for the opt-in mode only.
