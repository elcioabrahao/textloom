# Lakeloom integration

Textloom and [Lakeloom](https://github.com/elcioabrahao/lakeloom) are separate services
(ADR 0002). This page is the contract between them. **The integration is optional**
(ADR 0029): without Lakeloom, Textloom reads the ontology from a file or a Git release,
exports facts and reports in standard formats, and delivers accepted vocabulary as an
ontology patch in SKOS/Turtle plus local synonyms. The guide asks each workspace which of the
two deliveries the user wants (`deliver_to`). Lakeloom names below were read from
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
5. ~~A `textloom-agent` client in the dev realm~~ **Done (2026-12-05)** in Lakeloom's
   `deploy/compose/keycloak-realm.json`: client credentials, default scopes
   `lakeloom:read lakeloom:propose`, audience `lakeloom`, **no optional scopes** (a request
   for `lakeloom:review` is refused). Dev secret `textloom-agent-dev-secret-not-for-production`.
6. ~~Bug: terms without a definition rejected~~ **Fixed (2026-12-05)** in Lakeloom: a
   `CREATE_TERM` without a definition now carries an empty description (OpenMetadata
   2.1.0-rc1 refused a missing one with `HTTP 400: query param description must not be
   null`). Verified live by `tests/contract/test_lakeloom.py`.

7. A configurable list of extra allowed hosts (DNS-rebinding protection) next to
   `LAKELOOM_PUBLIC_URL`: today only loopback names and the public URL are accepted, so a
   container calling `host.docker.internal:8000` gets `421 Invalid Host header`. Textloom's
   dev stack works around it with a port forwarder (ADR 0019).
8. **Bug (round trip):** importing cigars ontology 2.1.0 (`import_model`, merge) and reading
   `lakeloom://models/cigars/ontology.ttl` back loses all 54 `skos:related` links (and the
   `relatedTo` property), one `owl:inverseOf`, one `owl:disjointWith`, and one
   `rdfs:label`/`rdfs:comment` (2874 → 2759 triples; found 2026-12-05). Consequence for
   Textloom: `related` candidates may re-propose links the source ontology already has.

Observed error format, for reference: a failing Lakeloom tool returns
`{"error": {"code", "message", "hint"}}` in its structured content; Textloom maps
`validation_error`, `conflict`, `not_found` and `forbidden` to its own `validation_error`
and keeps Lakeloom's code in `details.lakeloom_error`.

Items 1–4 and 7 are proposals and 8 is a bug, to be opened as issues on the Lakeloom repository (owner's decision, M2 item 14); 5 and 6 are fixed on Lakeloom branch `fix/textloom-integration`.

## 4. Running both locally

Lakeloom runs as its own compose project (`../lakeloom/deploy/compose`); Textloom's dev stack
(`deploy/compose`) reaches it through the host (`host.docker.internal:8000` for MCP and
`:8180` for its Keycloak). Compose cannot start another project's file from a profile, so
the two stacks are started separately (ADR 0019):

```bash
docker compose -f ../lakeloom/deploy/compose/docker-compose.yml up -d
uv run python scripts/dev/create_textloom_agent.py          # writes the dev secret file
docker compose -f deploy/compose/docker-compose.yml up -d --build
uv run pytest -m contract                                    # S3, Keycloak, Postgres, Lakeloom
```

Textloom's own principals (people and agents calling Textloom) come from a separate dev realm,
`textloom`, in Textloom's Keycloak (`deploy/compose/keycloak-realm.json`). The client Textloom
uses to call Lakeloom (`textloom-agent`) lives in Lakeloom's realm.
