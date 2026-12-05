# Operator guide

Operators decide what Textloom may read and where it may write. Agents only reference what is
configured here, by name (NFR-SEC-06).

## Install and run

```bash
uv sync                         # server only (no torch, no Docling)
uv sync --extra nlp             # + Docling, needed to parse PDF and DOCX
uv sync --extra cloud           # + s3fs, gcsfs, adlfs

uv sync --extra nlp --group models   # worker: Docling, spaCy (+ en_core_web_sm), GLiNER, ...
uv run textloom models download       # pinned model revisions into TEXTLOOM_MODEL_CACHE
uv run textloom models list           # models, licences, allowed or blocked

uv run textloom db-upgrade
uv run textloom serve                     # stdio (local assistant)
uv run textloom serve --transport http    # Streamable HTTP at /mcp, /healthz, /readyz, /metrics
uv run textloom worker                    # pipeline previews, extraction jobs, benchmark runs
uv run textloom worker --metrics-port 9464   # also serve per-stage Prometheus metrics
uv run textloom bench --subset ci         # Text2KGBench (downloads the data on first use)
```

Metrics (NFR-OPS-01): the server's `/metrics` has state gauges (`textloom_jobs`,
`textloom_job_documents`, `textloom_previews` by status); each worker's `/metrics` has
counters per stage (`textloom_stage_seconds_total`, `textloom_stage_documents_total`) and
for documents, facts by status, rejections by rule, candidate occurrences, LLM tokens and
previews. Scrape every worker.

Language packs (FR-EXT-11, ADR 0017): English is built in. Other languages are Python
packages registered under the `textloom.languages` entry point (example:
`packs/textloom-lang-pt`). Documents in a language without a pack are processed in fallback
mode and listed in the job report.

With `TEXTLOOM_ENV=production` models are never downloaded at run time: run
`textloom models download` into the model cache volume first, or bake it into a derived
image (NFR-DEP-02).

## Images

Built from `deploy/Dockerfile` (ADR 0026); all run as uid 10001 and carry an SBOM when built
by the release workflow.

| Image | Target | Platforms | Notes |
| --- | --- | --- | --- |
| `textloom` | `server` | amd64, arm64 | No NLP dependencies (TC-12); runs migrations, then `serve` on 8080 |
| `textloom-worker:cpu` | `worker` | amd64, arm64 | CPU PyTorch (ADR 0020) |
| `textloom-worker:gpu` | `worker-gpu` | amd64 | CUDA 13 PyTorch; needs an NVIDIA driver R580+ and the NVIDIA container toolkit; `TEXTLOOM_DEVICE=auto` |

```bash
docker build -f deploy/Dockerfile --target server -t textloom .
docker buildx build -f deploy/Dockerfile --target worker --platform linux/amd64,linux/arm64 \
    -t textloom-worker:cpu .
docker buildx build -f deploy/Dockerfile --target worker-gpu --platform linux/amd64 \
    -t textloom-worker:gpu .
docker run --gpus all -v models:/models textloom-worker:gpu   # plus the usual settings
```

Models are not in the images: mount a volume at `/models` and fill it with
`textloom models download`.

## Development stack

`deploy/compose/docker-compose.yml` (ADR 0019) runs Postgres, an S3 store (SeaweedFS) seeded
with the fixture corpus, Keycloak with the `textloom` dev realm, the server and a worker:

```bash
docker compose -f deploy/compose/docker-compose.yml up -d --build
uv run pytest -m contract
```

| Service | Host address |
| --- | --- |
| MCP server | http://localhost:18000/mcp (`/healthz`, `/readyz`, `/metrics`) |
| Keycloak | http://localhost:18080, realm `textloom` (agent `textloom-dev-agent`, user `curator`) |
| S3 | http://localhost:18333, bucket `textloom-docs` |
| Postgres | localhost:15432, database `textloom` |
| Worker metrics | http://localhost:19464/metrics |

All credentials in it are development values. For Lakeloom, see
`docs/lakeloom-integration.md` §4. Install the `postgres` extra (`pg8000`) to use
`TEXTLOOM_DATABASE_URL=postgresql+pg8000://...`.

## Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `TEXTLOOM_ENV` | `development` | `production` refuses HTTP without OIDC |
| `TEXTLOOM_DATABASE_URL` | `sqlite:////data/textloom.db` | State store (SQLite or PostgreSQL) |
| `TEXTLOOM_CONFIG_FILE` | `/config/textloom.yaml` | The file below |
| `TEXTLOOM_OIDC_ISSUER`, `TEXTLOOM_OIDC_AUDIENCE` | — | JWT validation for HTTP |
| `TEXTLOOM_OIDC_JWKS_URL` | from discovery | JWKS URL when the issuer's public URL is not reachable from the server |
| `TEXTLOOM_RESOURCE_URL` | — | Public URL of `/mcp` (RFC 9728 metadata); required with OIDC |
| `TEXTLOOM_LAKELOOM_URL`, `TEXTLOOM_LAKELOOM_CLIENT_ID`, `TEXTLOOM_LAKELOOM_CLIENT_SECRET_FILE` | — | Lakeloom as agent principal |
| `TEXTLOOM_CACHE_DIR` | `/data/cache` | Git checkouts of ontology releases |
| `TEXTLOOM_MAX_DOC_MB`, `TEXTLOOM_MAX_PAGES` | `100`, `2000` | Per-document limits |
| `TEXTLOOM_GUIDE_MAX_STEPS` | `5` | Default `limit` of `get_next_steps` |
| `TEXTLOOM_MODEL_CACHE` | `/models` | Hugging Face model cache (pinned revisions) |
| `TEXTLOOM_DEVICE` | `cpu` | Torch device for GLiNER and the embedding model: `cpu`, `cuda`, or `auto` (CUDA when available; the GPU image's default) |
| `TEXTLOOM_ADJUDICATOR_PROVIDER` | unset | `jev` (TypeSafe Jev) or `openrouter`: enables the optional adjudicator |
| `TEXTLOOM_LLM_PROVIDER` | `openrouter` | Generative provider (OpenAI-compatible API) for the `llm-only` baseline |
| `TEXTLOOM_LLM_MODEL` | `deepseek/deepseek-v4-flash` | Generative model |
| `TEXTLOOM_LLM_BASE_URL` | `https://openrouter.ai/api/v1` | Any OpenAI-compatible endpoint (e.g. a local server) |
| `TEXTLOOM_JEV_MODEL`, `TEXTLOOM_JEV_BASE_URL` | `~typesafe/jev-latest`, `https://openrouter.ai/api` | Jev through OpenRouter (or `jev-latest` at `https://api.typesafe.ai` with `TYPESAFE_API_KEY`) |
| `TEXTLOOM_BENCHMARK_DATA` | `benchmarks/data` | Where benchmark data is downloaded |
| `OPENROUTER_API_KEY` / `OPENROUTER_API_KEY_FILE` | — | Key for OpenRouter (never logged) |
| `TYPESAFE_API_KEY` / `TYPESAFE_API_KEY_FILE` | — | Optional direct key for TypeSafe |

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
- `exports`: allowed export destinations (`name`, `uri`) for `export_results`.
- `default_preset`: the preset the guide proposes for new workspaces (default `balanced`).
- `guide`: thresholds of guide signals (G3, G9, G11, G12, G13, G14; see `core/next_steps.py`).
- `scope_groups`: IdP groups to Textloom scopes (`textloom:read`, `run`, `review`,
  `submit`, `admin`).

## Audit

Every write is recorded in the `audit_log` table and as a JSON line on the `textloom.audit`
logger.
