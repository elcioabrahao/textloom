# 0029. Results without Lakeloom; the guide asks where results go

- Status: accepted (owner decision, 2026-12-06: M3 item 12)
- Date: 2026-12-06
- Requirements: FR-VAL-04, FR-OUT-08, FR-OUT-09, FR-OUT-10, FR-GDE-02, FR-GDE-05, FR-GDE-07,
  FR-GDE-11; amends ADR 0002 and ADR 0016

## Context

The owner was concerned that Textloom depends too much on Lakeloom and cannot produce
deliverables of business value without it. An analysis of the code (2026-12-06) found that
the coupling is narrow: the ontology loads from a file or a Git release, and extraction,
facts with evidence, RDF export and candidate review run without Lakeloom. But the loop did
not close for a user without Lakeloom:

1. `export_results` writes only to destinations in the configuration file, and the example
   file declared none: following the Quick start, exporting failed.
2. Accepted candidates had one way out, `submit_to_lakeloom`; there was no way to apply them
   locally or hand them to whoever maintains the ontology.
3. The guide proposed "Send to Lakeloom" (G5) even when no Lakeloom was configured, and the
   `review_candidates` prompt ended there.
4. Facts flagged `needs_review` could never be decided: the guide (G7) asked for a decision,
   but there was no tool to record one, and exports take valid facts only.
5. Facts came out only as RDF: useful for a triple store, not for people with a spreadsheet;
   the job report could be read only in the conversation.

## Decision

Lakeloom becomes one destination among others; every other deliverable is produced in
standard formats without it.

- **Export destination `local`** always exists: the folder `TEXTLOOM_EXPORT_DIR` (default
  `/data/exports`, inside the containers' data volume), unless the configuration declares a
  destination named `local`. `get_server_info` lists the destinations and says whether
  Lakeloom is configured.
- **More formats in `export_results`:** facts as CSV (one row per fact: IRIs and labels,
  status, review decision, confidence, extractors, violated rule, document, page, offsets,
  quoted passage) besides Turtle and JSON-LD; the job report as Markdown. Cells that a
  spreadsheet would run as formulas (`=`, `+`, `-`, `@`, tab, CR first) get a leading
  apostrophe, here and in the candidates CSV (document text is untrusted). XLSX was not
  added: CSV opens in every spreadsheet without a new dependency.
- **Decisions on facts** (`mark_facts`, human principal only, like `mark_candidates`):
  `accepted` makes a fact valid, `rejected` (reason required) drops it. Kept in `fact_marks`
  (migration 0006) by the stable fact id, so they survive new jobs; applied by `list_facts`
  and every export, shown as the CSV `review` column and `tl:reviewDecision` in RDF.
- **Local delivery of accepted candidates** (`deliver_candidates_locally`, two calls): an
  ontology patch in SKOS/Turtle, written to an export destination, for the ontology's owner
  to merge in any editor or repository:
  - new term → `skos:Concept` with `skos:prefLabel` (tagged with the language of the document
    it came from) and `skos:broader` its parent; IRI in the ontology's own namespace (the
    most common among its concepts), label percent-encoded so any script works;
  - synonym → `skos:altLabel`; hierarchy → `skos:broader`; association → `skos:related`;
  - every change has a `skos:editorialNote` with the candidate id and its passage; no
    definitions (FR-CAN-05); the patch is an `owl:Ontology` with PROV-O provenance.

  SKOS was chosen over OWL axioms because Textloom compiles both and a SKOS statement is
  what a candidate is (a label, a broader/related link); an OWL-only ontology maps them in
  its editor. With `apply_synonyms` (default), accepted synonyms also go into the
  workspace's `local_synonyms` override, so the next run uses them at once (the profile
  changes and the guide asks for a preview). A local delivery is recorded as a `Submission`
  with `model = "local"` and status `applied`, so review counts treat it like a Lakeloom
  proposal and `get_submissions` lists it; it is never polled.
- **The guide asks where results go** (signal G16, workspace option `deliver_to`:
  `lakeloom` | `local`): tier 3 during setup, tier 2 once a job has results; the suggested
  answer is `lakeloom` only when Lakeloom is configured. G5 follows the answer: a local patch
  (`deliver_candidates_locally`), Lakeloom drafts (`submit_to_lakeloom`), or, when Lakeloom
  was chosen but is not configured, a step that offers local delivery. Nothing is proposed
  before the answer. G16 also suggests exporting the valid facts of the current job until
  they have been exported (from the audit log), for both answers: facts never go to
  Lakeloom, which governs the model, not the facts. G7 and the `review` stage count only
  undecided facts. Deliverables add the job report and the ontology patch.
- **Prompts:** `review_facts` (one decision per fact, by a person) and `deliver_results` (ask
  Lakeloom or local, then export facts, report and vocabulary); `start_here`,
  `extract_from_corpus` and `review_candidates` ask the question.

## Consequences

- A user with no Lakeloom gets, by following the guide: facts as CSV/Turtle/JSON-LD, a
  Markdown report, decisions on flagged facts, a vocabulary patch and better extraction from
  accepted synonyms. `tests/unit/test_local_delivery.py` runs that path end to end with no
  Lakeloom configured.
- The Lakeloom path is unchanged once the user answers `lakeloom`.
- Entity consolidation across documents (aliases, coreference) is still missing: an
  individual's IRI is derived from its surface text. It matters for a business knowledge
  graph and is left for a separate item, to be measured first.
- Pushing facts to a triple store (FR-OUT-07, MAY) is still not built; Turtle files can be
  loaded with any store's bulk loader.
