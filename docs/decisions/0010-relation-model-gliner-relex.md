# 0010. Zero-shot relation model: GLiNER-relex (Apache-2.0)

- Status: accepted
- Date: 2026-11-29
- Requirements: Q-2, FR-EXT-04, FR-LIC-01, FR-LIC-02
- Supersedes: the "GLiNER-relex: not confirmed" row of [ADR 0003](0003-model-and-data-licence-policy.md)

## Context

Q-2 picks GLiNER-relex if its licence is confirmed permissive, else GLiNER2 plus dependency
rules. ADR 0003 listed GLiNER-relex as "not confirmed".

## Findings (2026-11-29)

- `knowledgator/gliner-relex-base-v1.0` (rev `e6a88004…`) and `-large-v1.0` (rev `4aedc922…`):
  `license: apache-2.0` in the model card metadata. The card describes neither the training
  data nor any data-licence caveat.
- They load with the `gliner` package (0.2.30, Apache-2.0): `GLiNER.from_pretrained(...)`, then
  `inference(texts, labels, relations, threshold, adjacency_threshold, relation_threshold,
  return_relations=True)`. That returns entities (`start`, `end`, `text`, `label`, `score`) and
  relations (`head`, `tail`, `relation`, `score`). Verified in the installed source
  (`UniEncoderSpanRelexGLiNER.inference`).
- `fastino/gliner2-*` are Apache-2.0 too. GLiREL (`jackboyla/glirel-large-v0`) has no licence
  metadata on its card; ADR 0003 records it as CC BY-NC-SA, so it stays out.

## Decision

The default relation model is **`gliner-relex-base`**; `gliner-relex-large` is registered as an
option. Both are pinned by revision in the model registry. Relation labels come only from the
profile's object properties, and the relation stage keeps only pairs whose types satisfy
domain and range (FR-EXT-04). Dependency-pattern rules run alongside the model (the `rules`
baseline uses only them).

## Consequences

- The default stays permissive. GLiNER2 needs no integration now.
- The training data is undocumented. If a data-licence problem surfaces, a new ADR moves the
  model to opt-in.
