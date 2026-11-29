# M0 — deferred items

Recorded at the end of M0 (2026-11-29). Each item names the milestone that should pick it up.

| Item | Requirement | Why deferred | Pick up in |
| --- | --- | --- | --- |
| `docker-compose.yml` (server + worker + MinIO + Keycloak, optional Lakeloom profile) | NFR-DEP-03 | Not in the M0 scope row; needed for contract tests | M1 (start) |
| Contract tests against MinIO and the Lakeloom dev stack | NFR-TST-03 | Need the compose file | M1 / M2 |
| Lakeloom **HTTP** fallback loader (`GET /v1/models/{slug}`) | FR-ONT-01 | MCP resources cover the default path; the HTTP paths for shapes/context are not confirmed in Lakeloom's docs | M1 |
| Surface `ontology_outdated` in the guide (`latest_release` exists for Git) | FR-ONT-07, G8 | G8 is an M2 signal; Lakeloom's release discovery tool not yet mapped | M2 |
| Pick labels and models by document language | FR-ONT-06 | Labels keep their language tags; selection belongs to the linguistic stage | M1 |
| Lemma matching | FR-ONT-02 (a) | Done by spaCy `PhraseMatcher(attr="LEMMA")` in the lexical stage | M1 |
| Ignore meta-classes (e.g. OpenMetadata `om:Glossary`, `om:GlossaryTerm`) in the compiler via a configurable namespace list | FR-ONT-04 | They show up as "classes without label"; harmless but noisy | M1 |
| Per-workspace authorisation by group | FR-WS-04 (SHOULD) | Scopes are global in M0 | M2 |
| `/metrics`, OpenTelemetry traces, JSON log formatting | NFR-OPS-01, TC-11 | `/healthz`, `/readyz` and the JSON audit lines exist | M1 |
| Warm parser process per worker | NFR-PERF-01 | Each PDF/DOCX parse starts a process (~1 s) | M1 (worker) |
| Tables from PDF (native pipeline has none) | FR-DOC-06 (SHOULD) | Needs `pdf_pipeline: standard` and TableFormer opt-in | M3 (format-loss test decides) |
| Container images, SBOM, container scanning | NFR-DEP-01, NFR-SEC-09 | M3 scope; CI already runs `pip-audit` | M3 |
| Docs site (MkDocs Material), MCP reference generated from schemas | NFR-OSS-05 | M3 scope | M3 |
| Project name on PyPI (`textloom` is taken) | Q-1, ADR 0009 | Needs the owner's decision | before first release |
| Git repository, first commit with DCO sign-off | NFR-OSS-04 | The folder is not a Git repository yet; commits wait for the owner | now |
