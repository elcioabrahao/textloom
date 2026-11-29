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

| Candidate kind (Textloom) | Lakeloom tool (as of v0.1.1) | Notes |
| --- | --- | --- |
| New term | `propose_add_concepts` | Definition left empty; definitional passages go in the rationale for the specialist |
| Synonym | `propose_change` (update concept alt labels) | Verify the operation schema with `tools/list` |
| Broader/narrower | `propose_add_hierarchy` | |
| Related | `propose_add_relation` | |
| Scope note from evidence | `propose_add_scope_note` | Optional |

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

Open these as issues on the Lakeloom repository when Textloom reaches M2.

## 4. Running both locally

The dev compose file offers a `lakeloom` profile that starts Lakeloom's own dev stack
(OpenMetadata, Keycloak, Gitea) next to Textloom, MinIO and a sample corpus. Both servers use
the same Keycloak realm; Textloom gets its own client (`textloom-agent`) with
`lakeloom:propose`.
