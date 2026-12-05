# Lakeloom integration

Textloom and [Lakeloom](https://github.com/elcioabrahao/lakeloom) are separate services
(ADR 0002). This page is the contract between them. Lakeloom names below were read from
Lakeloom's source on 2026-11-29 (v0.1.1, pre-1.0): **discover them with `tools/list` at
runtime and map them in configuration**; never hard-code them.

## 1. Reading the ontology (Lakeloom → Textloom)

| Source | What Textloom reads | When |
| --- | --- | --- |
| MCP resources | `lakeloom://models/{slug}/ontology.ttl`, `lakeloom://models/{slug}/shapes.ttl`, `lakeloom://models/{slug}/context.jsonld` | Default when a Lakeloom endpoint is configured |
| HTTP API | `GET /v1/models/{slug}` with `Accept: text/turtle` (and shapes/context) | When MCP is not available to the worker |
| Git | Tag `<model-slug>/v<semver>` in the Lakeloom release repository | Offline or air-gapped use |

The profile records the release tag (or ETag/commit) and content hash. Signal G8 compares it
with the latest release to suggest a recompile.

## 2. Sending candidates (Textloom → Lakeloom)

Textloom authenticates to Lakeloom as an **agent principal** (OAuth client credentials,
scope `lakeloom:propose`). It creates **draft** proposals only. Agents cannot approve in
Lakeloom (FR-REV-01 there) and Textloom never calls `review_proposal`.

Verified against Lakeloom `1519e8c` and its running dev stack on 2026-11-29 (ADR 0016):

| Candidate kind (Textloom) | Lakeloom tool | Arguments Textloom sends |
| --- | --- | --- |
| New term (or new child of a known concept) | `propose_add_concepts` | `model`, `terms[{name, broader?}]` (name matches `^[A-Za-z][A-Za-z0-9_ ]{0,127}$`; no definition), `note` (provenance); at most 50 terms per proposal |
| Known child under a known parent | `propose_add_relation` | `model`, `source`, `target`, `relation: "broader"`, `note` |
| Association between known concepts | `propose_add_relation` | `relation: "related"` |
| Synonym of a known concept | `propose_change` | `proposal_id` (first draft of the batch or an open Textloom draft), `operations[{op: "add_synonym", concept_fqn, synonym}]`, at most 200 per call |
| Submit for review (only on the user's request) | `submit_proposal` | `proposal_id` |
| Track state | `get_proposal` | `proposal_id`; states `draft, submitted, changes_requested, applied, apply_failed, rejected, discarded` |

Concepts are referred to by FQN (`om:fullyQualifiedName`, e.g. `cigars.Wrapper Colors.Maduro`)
when the ontology has it. Textloom's Lakeloom session refuses `review_proposal`.

Then:

- The user, through the assistant, calls Lakeloom's `submit_proposal` (Textloom's
  `send_to_lakeloom` prompt explains this; Textloom MAY offer to call it with consent, as the
  same agent principal).
- A human reviewer uses Lakeloom's `list_pending_reviews` / `review_proposal`.
- Textloom polls `get_proposal` to track state (`get_submissions`, signal G6).

Batches are split to respect Lakeloom's per-proposal operation limit (default 50,
FR-PRO-08 there) and its per-call limit.

### Provenance until Lakeloom has a structured field

Each proposal's rationale/`note` carries a compact, machine-readable block:

```
textloom: workspace=<id> job=<id> candidate=<id> method=nlp_noun_phrase
evidence: s3://bucket/path/doc.pdf#sha256=<hash>;page=12;chars=1043-1088
```

Text quoted from documents is untrusted; Lakeloom already renders such text as quoted data.

## 3. Proposed Lakeloom follow-up (optional, not required for v1)

1. A structured provenance object on proposals: `source_type` (`lake_scan` | `document`),
   `source_uri`, `content_hash`, `locator` (page, offsets), `extraction_method`
   (the values already listed in Lakeloom's `docs/ontology-pipeline-guide.md`).
2. A Lakeloom guide signal: "N proposals from documents wait for review", so
   Lakeloom's `get_next_steps` shows Textloom's contributions alongside lake scans.
3. Optional `import_candidates` tool accepting Textloom's candidate CSV as one reviewable
   draft (dry run first), similar to Lakeloom's `import_model`.

4. A way to open an empty draft (or a `propose_add_synonyms` tool): today synonyms of
   existing concepts can only be appended to an existing draft with `propose_change`.
5. A `textloom-agent` client in the dev realm (`deploy/compose/keycloak-realm.json`): same
   as `lakeloom-agent` (client credentials, default scopes `lakeloom:read lakeloom:propose`,
   audience mapper `audience-lakeloom`) and **no optional scopes**, so it can never obtain
   `lakeloom:review`, `publish` or `admin`. (Created in the running dev stack on 2026-12-05
   by `scripts/dev/create_textloom_agent.py`; the realm file in Lakeloom still lacks it.)
6. **Bug, blocks term candidates:** `propose_add_concepts` with a term that has no
   `definition` fails: Lakeloom sends OpenMetadata a null `description` when it creates the
   change set (`HTTP 400: query param description must not be null`), although `TermDraft`
   documents `definition` as optional. Textloom never generates definitions (FR-CAN-05), so
   every new-term candidate fails until Lakeloom sends an empty description (or a placeholder
   that reviewers see). Found by the contract test
   `tests/contract/test_lakeloom.py::test_fr_can_05_term_without_definition_becomes_a_draft`
   (strict xfail; it will start failing when Lakeloom is fixed, as a reminder to drop the
   marker). Verified 2026-12-05 against the running dev stack.

Observed error format, for reference: a failing Lakeloom tool returns
`{"error": {"code", "message", "hint"}}` in its structured content; Textloom maps
`validation_error`, `conflict`, `not_found` and `forbidden` to its own `validation_error`
and keeps Lakeloom's code in `details.lakeloom_error`.

These are to be opened as issues on the Lakeloom repository (owner's decision, M2 item 14).

## 4. Running both locally

Lakeloom runs as its own compose project (`../lakeloom/deploy/compose`); Textloom's dev stack
(`deploy/compose`) reaches it through the host (`host.docker.internal:8000` for MCP and
`:8180` for its Keycloak). Compose cannot start another project's file from a profile, so
the two stacks are started separately (ADR 0019):

```bash
docker compose -f ../lakeloom/deploy/compose/docker-compose.yml up -d
uv run python scripts/dev/create_textloom_agent.py          # once: textloom-agent client
export TEXTLOOM_LAKELOOM_CLIENT_SECRET="$(cat ~/.config/textloom/lakeloom_client_secret)"
docker compose -f deploy/compose/docker-compose.yml up -d --build
uv run pytest -m contract                                    # S3, Keycloak, Postgres, Lakeloom
```

Textloom's own principals (people and agents calling Textloom) come from a separate dev realm,
`textloom`, in Textloom's Keycloak (`deploy/compose/keycloak-realm.json`). The client Textloom
uses to call Lakeloom (`textloom-agent`) lives in Lakeloom's realm.
