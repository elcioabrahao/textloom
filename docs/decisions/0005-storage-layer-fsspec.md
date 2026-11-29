# 0005. Storage layer: fsspec

- Status: accepted
- Date: 2026-11-29
- Requirements: TC-7, Q-3, FR-DOC-01, FR-DOC-02, NFR-SEC-06

## Context

TC-7 asks for fsspec or obstore. Q-3 defaults to fsspec.

## Decision

Use **fsspec** 2026.9 with `s3fs`, `gcsfs`, `adlfs` in the `cloud` extra. `file://` works
without extras. Every access goes through `storage.allowlist.Allowlist`, which normalises the
URI (`..`, duplicate slashes, and `realpath` for `file://` so symlinks cannot escape) before
checking it against the configured prefixes. Listings re-check every child URI. Credentials
are fsspec options whose values come from environment variables named in the bucket
configuration (`storage_options: {key: AWS_ACCESS_KEY_ID}`), never from agents.

The ETag recorded per document is the first of `ETag`, `etag`, `md5Hash`, `version_id`,
`generation` the driver returns, else `mtime:<value>`. When the ETag is unchanged the
SHA-256 is not recomputed.

## Consequences

- Wide driver support; throughput to be revisited with the first benchmark (obstore remains
  an option behind the same `Storage` class).
- Contract tests against MinIO (`-m contract`) are still to be written (M0 deferred).
