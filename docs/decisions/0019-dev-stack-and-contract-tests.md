# 0019. Development stack and contract tests

- Status: accepted
- Date: 2026-12-05
- Requirements: NFR-DEP-03, NFR-DEP-04, NFR-TST-03, NFR-SEC-01, NFR-SEC-02, NFR-OPS-01

## Context

NFR-DEP-03 asks for a compose file with the Textloom server and worker, MinIO with a sample
corpus, Keycloak, and an optional profile that also starts Lakeloom's dev stack. NFR-TST-03
asks for contract tests against MinIO and Lakeloom. Building it surfaced facts the
requirements did not anticipate.

## Decision

- **SeaweedFS instead of MinIO.** MinIO no longer publishes container images
  (`minio/minio` is gone from Docker Hub; the Quay mirror needs authentication). The
  requirement is about an S3-compatible store with a sample corpus; SeaweedFS
  (`chrislusf/seaweedfs:4.50`, Apache-2.0) serves the S3 API with static credentials. The
  Textloom code is unaffected (fsspec/s3fs with `endpoint_url`). Any S3-compatible store can
  replace it.
- **Lakeloom as a separate stack, not a profile.** Compose cannot conditionally include
  another project's file, and Lakeloom's stack (OpenMetadata, Elasticsearch, Gitea, Keycloak)
  has its own lifecycle. Textloom's containers reach it through `host.docker.internal`; the
  commands are in `docs/lakeloom-integration.md` §4.
- **Postgres through pg8000** (BSD-3-Clause, pure Python) in a new `postgres` extra, instead
  of psycopg (LGPL-3.0), to keep the default dependency set permissive (ADR 0003).
- **Two images from one Dockerfile** (`deploy/Dockerfile`): `server` without NLP
  dependencies (TC-12) applies the migrations at start; `worker` adds the `nlp` extra and the
  pinned spaCy model and serves metrics on 9464.
- **A Textloom dev realm** (`deploy/compose/keycloak-realm.json`): scopes `textloom:*`, an
  agent client `textloom-dev-agent` (client credentials, read+run), a public client
  `textloom-cli` with a `curator` user in group `curators`. Fixed dev secrets, marked as such.
  `TEXTLOOM_OIDC_JWKS_URL` lets the server fetch keys from `keycloak:8080` while tokens carry
  the public issuer `localhost:18080`.
- **Agent detection fix.** Keycloak service-account tokens have `sub` = a service-account
  user and `azp` = the client, so the old test (`sub != client_id` means a person) classed
  agents as people. `is_human` now also treats a `client_id` claim (Keycloak) or
  `gty=client-credentials` (Auth0) as an agent. Covered by unit tests and a contract test
  with real tokens.
- **Contract tests** live in `tests/contract` (marker `contract`), default to the compose host
  ports, and skip a service that is not reachable. They cover: the S3 corpus (register,
  preview), Keycloak principals, the HTTP server with real tokens (an agent cannot mark),
  job leases on Postgres with eight concurrent workers, and Lakeloom (draft, read state,
  refuse review on both sides, discard the test's own draft).

- **Parse memory limit on resident memory.** In the Linux worker every PDF failed with
  `std::bad_alloc`: the parse child's address-space limit (`RLIMIT_AS`, 2 GB) counted the
  ~5.7 GB of virtual memory Docling's native libraries reserve, while the real peak was
  ~0.7 GB; results also varied between runs at the same limit. macOS ignores `RLIMIT_AS`,
  so it never showed locally. The parent now polls the child's RSS (`/proc`, or `ps`) and
  kills it above `parsing.memory_limit_mb` (`reason: memory`), next to the timeout.
- **Guide fix from the smoke run.** After `register_corpus`, the setup step offered a
  workspace for the oldest corpus even when it already had one; it now offers the newest
  corpus without a workspace.
- **Reaching Lakeloom from a container (2026-12-05, M2 exit-gate run).** Lakeloom's MCP
  endpoint has DNS-rebinding protection that accepts only loopback Host headers and its own
  public URL, so `http://host.docker.internal:8000/mcp` answered **421 Invalid Host header**;
  and Lakeloom's Keycloak would have put `host.docker.internal:8180` in the token's `iss`.
  The contract tests did not see it because they run on the host. Simplest fix without
  touching Lakeloom: a `lakeloom-forward` service (the server image running
  `deploy/compose/forward.py`, no new image) shares the server's network namespace and
  forwards `localhost:8000` and `localhost:8180` to the host, so the server reaches Lakeloom
  exactly as a host client does. Only the server talks to Lakeloom. A configurable list of
  extra allowed hosts in Lakeloom is follow-up 7 in `docs/lakeloom-integration.md`.
  The same run showed the handshake failure surfacing as an untyped "Error executing tool"
  (the SDK wraps it in an ExceptionGroup); it is now `upstream_unavailable` with a hint.

## Consequences

- `docker compose -f deploy/compose/docker-compose.yml up -d --build` gives a working stack;
  `scripts/dev/compose_smoke.py` runs a job over the S3 corpus through the HTTP server with
  a Keycloak token (15/15 documents on 2026-12-05).
- The worker image is 21.6 GB, mostly CUDA wheels of PyTorch pulled on Linux. A CPU-only
  PyTorch index for the worker image is follow-up work.
- The Lakeloom contract run found a Lakeloom bug (terms without a definition are rejected)
  and a Textloom bug (Lakeloom's nested error format was reported as `upstream_unavailable`).
  Both are fixed (the Lakeloom one on its branch `fix/textloom-integration`, verified by the
  contract test that had been a strict xfail).
