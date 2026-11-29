# 0016. Candidates and Lakeloom submission

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-CAN-01..06, FR-OUT-02..05, NFR-SEC-02, FR-GDE-05

## Context

M2 turns text into vocabulary proposals for Lakeloom. The Lakeloom contract was read from its
source (`1519e8c`) and its running dev stack (docs/backlog/m2-plan.md). Three facts constrain
the design:

1. Lakeloom has **no CSV import**. It imports RDF and exports `glossary.csv`.
2. Lakeloom has **no tool that opens an empty draft**. `propose_change` appends to an existing
   draft, and synonyms of existing concepts can only be added that way.
3. Lakeloom term names must match `^[A-Za-z][A-Za-z0-9_ ]{0,127}$`.

## Decision

- **Generators** (English patterns; language packs later, ADR 0014):
  - noun chunks without leading generic modifiers, grouped by lemma and scored by C-value;
  - unlinked zero-shot mentions;
  - synonym patterns and high-confidence new surface forms;
  - Hearst patterns with a known concept as parent;
  - sentence co-occurrence turned into PMI;
  - definitional passages ("Y is a ...") attached, never generated.

  Single common nouns need at least 3 occurrences. Labels already in the model are excluded.
- **Keys** are stable: a term is keyed by its lemma; the other kinds by their labels and
  concepts. Marks are kept per workspace and key, so they survive new jobs. The latest mark
  wins, and history is kept.
- **CSV** follows the columns of Lakeloom's `glossary.csv`, with Textloom's columns appended.
- **Submission plan:**
  - new terms (and new children) go to `propose_add_concepts`, in batches of 50, with an
    empty definition and the parent as `broader`;
  - known–known hierarchy goes to `propose_add_relation(broader)`;
  - associations go to `propose_add_relation(related)`;
  - synonyms go as `add_synonym` through `propose_change` on the first draft of the batch,
    or on an open Textloom draft of the same model. Without either they are refused with a
    hint.

  Concepts are referred to by their OpenMetadata FQN when the ontology carries
  `om:fullyQualifiedName`, else by label or IRI. Every proposal note carries the provenance
  block of docs/lakeloom-integration.md §2 (FR-OUT-04).
- **Never review:** `LakeloomSession.call` refuses `review_proposal`, and the dev agent
  principal has no review scope. Submitting drafts for review happens only when the user
  asks (`submit: true`, or Lakeloom's `submit_proposal`).
- **Guide:** stage `submit` covers accepted-but-unsent candidates and proposals that are
  draft, submitted or changes_requested. `maintain` follows once proposals are final.

## Consequences

- A synonym-only batch needs an open draft. Lakeloom follow-up: a tool that opens a draft, or
  `propose_add_synonyms`.
- Candidate quality is heuristic. It is measured on the cigars corpus (gold `new_terms`,
  `synonym_candidates`) and will be on ACTER (FR-EVAL-05, M3).
