# M2 Candidates + Lakeloom — plan

- Date: 2026-11-29
- Scope: REQUIREMENTS.md §13, row M2, plus the items M0/M1 deferred to M2.

## Exit gate

A candidate from the cigars corpus becomes a Lakeloom draft, is submitted, and is approved by
a human in the Lakeloom dev stack. The guide then moves the workspace to `maintain`.

## Facts verified before planning (Lakeloom `1519e8c`, running dev stack, 2026-11-29)

| Item | Finding | Consequence |
| --- | --- | --- |
| Endpoint | MCP at `http://localhost:8000/mcp`; Keycloak realm `lakeloom` at `http://localhost:8180` | Configuration only (NFR-SEC-06) |
| Agent principal | Realm client `lakeloom-agent` (client credentials) gets `lakeloom:read lakeloom:propose`, never `lakeloom:review` | Textloom cannot approve, by construction as well as by rule |
| Tools (`tools/list`, 56) | `propose_add_concepts`, `propose_add_hierarchy`, `propose_add_relation`, `propose_change`, `propose_add_scope_note`, `submit_proposal`, `get_proposal`, `list_pending_reviews`, `review_proposal` | Names mapped in config and checked at runtime |
| New terms | `propose_add_concepts(model, terms[TermDraft], note)`. `TermDraft.name`: letters, digits, spaces, underscores, starts with a letter, at most 128 characters; optional `definition`, `broader`, `synonyms`, `scope_note`; at most 500 terms per call | Candidate names are normalised to that pattern or not proposed. Definition left empty (FR-CAN-05) |
| Hierarchy | `propose_add_hierarchy` creates **new** children under a parent; `propose_add_relation(relation="broader")` links two **existing** concepts | Two paths, by whether the child exists |
| Synonyms of existing concepts | `propose_change(proposal_id, operations=[{op: add_synonym, concept_fqn, synonym}])`; at most 200 operations per call | Needs a draft to append to |
| Proposal states | `draft, submitted, discarded, applied, apply_failed, rejected, changes_requested` | Submission tracking (FR-OUT-05, G6) |
| Resources | `lakeloom://models/{slug}/ontology.{ext}`, `shapes.ttl`, `context.jsonld` | The M0 loader works as configured |
| Models present | Only `retail` (20 terms); **no `cigars` model** | The cigars model must be created in the dev Lakeloom (owner's decision) |

## Work items (in order)

| # | Item | Requirements |
| --- | --- | --- |
| 1 | Candidate model and store: kind (term, synonym, broader, related), pipeline stage (vocabulary, taxonomy, thesaurus, ontology), stable key, support, confidence, evidence, method | FR-CAN-04, FR-VAL-03 |
| 2 | Generators: noun-chunk terms scored by C-value against the corpus; unlinked mentions; synonym patterns ("also known as", "also called", "(or X)", acronyms in parentheses, "call ... a"); new surface forms linked with high confidence; Hearst patterns; PMI between linked concepts; definitional passages ("X is a ...") | FR-CAN-01, -02, -03, -05 |
| 3 | Per-document occurrences in a `candidates` stage; corpus aggregation when the job finishes | FR-EXT-01 |
| 4 | Review marks (`accepted`, `rejected` with a reason, `deferred`), per workspace, kept across jobs; `mark_candidates` requires a human principal | FR-CAN-06, NFR-SEC-02 |
| 5 | Candidates as JSON and CSV in Lakeloom's vocabulary-import layout | FR-OUT-02 |
| 6 | Lakeloom client: agent principal, tool names from config checked with `tools/list`, batching under the limits | FR-OUT-03 |
| 7 | `submit_to_lakeloom` (two-call confirm): accepted candidates become draft proposals with provenance in `note`; never `review_proposal`; optional `submit_proposal` with consent | FR-OUT-03, FR-OUT-04, FR-AGT-03 |
| 8 | Submission tracking (`get_submissions`, polling `get_proposal`) | FR-OUT-05 |
| 9 | Guide: G5, G6, G7 (candidates), G8 (newer ontology release); stage `submit`; candidate-list and review-summary deliverables | FR-GDE-02, -05, -07 |
| 10 | Prompts `review_candidates`, `send_to_lakeloom`, `explain_fact` | FR-GDE-11 |
| 11 | Language packs: `textloom.languages` entry point, English pack holding the language resources now in the core | FR-EXT-11, ADR 0014 |
| 12 | Deferred from M1: full-pipeline preview as a short worker job; per-class thresholds; `/metrics` | §4.3, FR-ONT-05, NFR-OPS-01 |
| 13 | `docker-compose.yml` (server, worker, MinIO, Keycloak; optional Lakeloom profile); contract tests (`-m contract`) against MinIO and Lakeloom: draft, read state, never approve | NFR-DEP-03, NFR-TST-03 |
| 14 | Lakeloom follow-up written in `docs/lakeloom-integration.md` (structured provenance field, guide signal, candidate import) | §13 M2 |
| 15 | Exit gate run on the cigars corpus; scripted agent reaches `submit`, then `maintain` after the human approval | Exit gate, NFR-TST-05 |

## Decisions needing the owner

1. Creating the `cigars` model in the running dev Lakeloom (from the cigars ontology 2.1.0).
2. Which Keycloak client Textloom uses in the dev stack: the existing `lakeloom-agent`, or a
   new `textloom-agent` client added to the realm (the integration doc's plan).

## Progress (2026-11-29)

| # | Status |
| --- | --- |
| 1–10 | **Done.** Candidates (model, generators, aggregation), marks (human only), JSON/CSV export, Lakeloom session (tool names checked with `tools/list`, never reviews), `submit_to_lakeloom` (two-call), `get_submissions`, guide G5–G8 and the `submit`/`maintain` stages, prompts `review_candidates`, `send_to_lakeloom`, `explain_fact`. The whole flow is tested against an in-process Lakeloom with the verified contracts (`test_m2_exit_gate_flow_to_maintain`). PyPI name `textloom-kg` (ADR 0009). |
| 11 | **Done (2026-12-05).** `textloom.languages` entry point, `LanguagePack` dataclass, built-in English pack holding the resources that were in the stages, language-neutral fallback reported in the job report, Portuguese moved to the example pack `packs/textloom-lang-pt` (ADR 0017). |
| 12 | **Done (2026-12-05).** Per-class thresholds applied in the mention stages, inherited from ancestors (FR-ONT-05). Pipeline preview as a queued worker task with two-call confirm and `get_preview`; G10 counts finished previews only (ADR 0018, migration 0004). Prometheus metrics: per-stage counters on the worker (`textloom worker --metrics-port`), state gauges on the server's `/metrics`, no new dependency. **Not done:** OpenTelemetry traces (NFR-OPS-01) → M3. |
| 13 | **Done (2026-12-05).** `deploy/Dockerfile` (server and worker images), `deploy/compose` (Postgres, SeaweedFS seeded with the fixture corpus, Keycloak `textloom` realm, server, worker), `postgres` extra with pg8000, contract tests in `tests/contract` (S3, Keycloak principals, HTTP server, Postgres leases with concurrent workers, Lakeloom draft/read/never approve). Fixed on the way: Keycloak service-account tokens were classed as human; Lakeloom's nested errors were reported as `upstream_unavailable`; the PDF memory limit (RLIMIT_AS) failed every PDF on Linux, replaced by an RSS watchdog; the setup hint named an older corpus (ADR 0019). Smoke run over compose: 15/15 documents. Worker image reduced from 21.6 GB to 5.2 GB with CPU-only PyTorch on Linux (ADR 0020). |
| 14 | Follow-ups in `docs/lakeloom-integration.md` §3. **5 and 6 fixed in Lakeloom** (branch `fix/textloom-integration`, 2026-12-05): terms without a definition are accepted (empty description); the dev realm defines `textloom-agent`. 1–4 (feature proposals) wait to be filed as issues. |
| 15 | **Done (2026-12-05): human approved the Textloom draft; `exit_gate_m2.py status` → `applied`, stage `maintain`. M2 closed; see `m2-deferred.md`.** Live run 2026-12-05 (`scripts/dev/exit_gate_m2.py`).** Cigars import proposal `prop_01M92KEN63GF3JFYQ1QBJS7X39` was approved by a human (status `applied`). Over compose + the Lakeloom dev stack: the agent (`textloom-dev-agent`) created workspace `gate-ee76d9` with ontology source `cigars-lakeloom` (285 terms read from Lakeloom), ran the job (15 documents, succeeded) → stage `review`, 79 candidates; the curator accepted 4 new terms (cabinet humidor, desktop humidor, golden wrapper, dark wrapper), deferred the rest → stage `submit`; `submit_to_lakeloom` (two calls, `submit: true`) created and submitted `prop_01M92VQ9BA9GRRH2A2334688E4`; the guide shows "waiting for a Lakeloom reviewer" (not actionable). **Waiting:** a human approves it in Lakeloom, then `exit_gate_m2.py status` must show stage `maintain`. Found on the way: 421 from Lakeloom inside containers (fixed in the dev stack, ADR 0019; Lakeloom follow-up 7); untyped handshake error (fixed); Lakeloom drops `skos:related` on round trip (follow-up 8); G13 steps for two properties had the same title (now name the property). Earlier: 2026-12-05: (a) `textloom-agent` created (token scopes `lakeloom:read lakeloom:propose`); (b) `cigars` model created and import proposal `prop_01M92KEN63GF3JFYQ1QBJS7X39` (311 operations) submitted. **Waiting**: a human approves it in Lakeloom. Earlier status: **Blocked on the owner** (live dev stack): (a) create the `textloom-agent` Keycloak client (the attempt through Keycloak's admin API was refused by the permission policy); (b) create the `cigars` model, which needs `lakeloom:admin`; (c) approve the import proposal and the Textloom drafts in Lakeloom (human only). |
