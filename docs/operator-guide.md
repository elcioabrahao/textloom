# Operator guide

Operators decide what Textloom may read and where it may write. Agents only reference what is
configured here, by name (NFR-SEC-06).

## Install and run

```bash
uv sync                         # server only (no torch, no Docling)
uv sync --extra nlp             # + Docling, needed to parse PDF and DOCX
uv sync --extra cloud           # + s3fs, gcsfs, adlfs

uv run textloom db-upgrade
uv run textloom serve                     # stdio (local assistant)
uv run textloom serve --transport http    # Streamable HTTP at /mcp, /healthz, /readyz
```

## Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `TEXTLOOM_ENV` | `development` | `production` refuses HTTP without OIDC |
| `TEXTLOOM_DATABASE_URL` | `sqlite:////data/textloom.db` | State store (SQLite or PostgreSQL) |
| `TEXTLOOM_CONFIG_FILE` | `/config/textloom.yaml` | The file below |
| `TEXTLOOM_OIDC_ISSUER`, `TEXTLOOM_OIDC_AUDIENCE` | — | JWT validation for HTTP |
| `TEXTLOOM_RESOURCE_URL` | — | Public URL of `/mcp` (RFC 9728 metadata); required with OIDC |
| `TEXTLOOM_LAKELOOM_URL`, `TEXTLOOM_LAKELOOM_CLIENT_ID`, `TEXTLOOM_LAKELOOM_CLIENT_SECRET_FILE` | — | Lakeloom as agent principal |
| `TEXTLOOM_CACHE_DIR` | `/data/cache` | Git checkouts of ontology releases |
| `TEXTLOOM_MAX_DOC_MB`, `TEXTLOOM_MAX_PAGES` | `100`, `2000` | Per-document limits |
| `TEXTLOOM_GUIDE_MAX_STEPS` | `5` | Default `limit` of `get_next_steps` |

Secrets come from the environment or `*_FILE`; they are never logged or returned.

## Configuration file

See [`deploy/textloom.example.yaml`](../deploy/textloom.example.yaml). Sections:

- `buckets`: allowed prefixes. A URI is allowed only if, after normalisation (`..`, symlinks
  for `file://`), it is inside one of them. Credentials: `storage_options` maps an fsspec
  option to the *name* of an environment variable.
- `ontology_sources`: `file` (a trusted local file), `git` (repository + tag; checked out
  into the cache; `tag_pattern` selects release tags) or `lakeloom` (model slug; read through
  Lakeloom's MCP resources).
- `lakeloom`: endpoint, token URL and the mapping of Lakeloom tool and resource names.
- `licences`: allowed licences; `opt_in` enables others and flags them in `get_server_info`.
- `parsing`: `native` PDF pipeline (no models) or `standard` (layout model, see ADR 0006).
- `guide`: thresholds of guide signals.
- `scope_groups`: IdP groups to Textloom scopes (`textloom:read`, `run`, `review`,
  `submit`, `admin`).

## Audit

Every write is recorded in the `audit_log` table and as a JSON line on the `textloom.audit`
logger.
