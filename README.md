# Textloom

**Read your documents through your ontology: extract facts and vocabulary from PDFs, Word
files and text in your buckets, guided by the semantic model you already curate, by talking
to an AI assistant.**

> **Status: alpha.** Usable for evaluation and pilots, not yet for production. Tool names
> may still change. Release 0.1.0 is on PyPI (`textloom-kg`) and GHCR. See
> [Status and limits](#status-and-limits).

Textloom is the companion of [Lakeloom](https://github.com/elcioabrahao/lakeloom): Lakeloom
governs the model, Textloom reads the documents. Each works without the other.

This README is the documentation. Design records live in `docs/` (see
[Project records](#project-records)).

- [Why Textloom](#why-textloom) · [How it works](#how-it-works) ·
  [What you get](#what-you-get-and-when) · [Quick start](#quick-start) ·
  [The guided workflow](#the-guided-workflow) · [MCP reference](#mcp-reference) ·
  [Running a server](#running-a-server) · [Configuration file](#configuration-file) ·
  [Quality](#quality) · [Design principles](#design-principles) ·
  [Status and limits](#status-and-limits) · [Contributing](#contributing) ·
  [Project records](#project-records)

## Why Textloom

Tools that build ontologies from documents with generative models alone produce long lists
that are hard to audit, change between runs and drift away from the vocabulary your
organisation agreed on. Textloom turns this around:

- **The ontology guides the reading.** Labels, synonyms, definitions, relations and SHACL
  shapes are compiled into an extraction profile that drives spaCy, zero-shot extractive
  models (GLiNER) and validation.
- **Every fact has evidence.** Each statement points to the document, page and exact passage
  it came from.
- **LLMs are optional referees, not the source.** An LLM can settle low-confidence cases,
  choosing only among options the extractors and the ontology allow.
- **Humans decide.** A specialist accepts or rejects facts and new vocabulary, with the
  evidence in front of them.
- **Standard deliverables, Lakeloom optional.** Facts come out as CSV (for spreadsheets),
  Turtle or JSON-LD (for a knowledge graph) and a Markdown report; accepted vocabulary as an
  ontology patch in SKOS/Turtle that any ontology editor or repository can merge. With
  [Lakeloom](https://github.com/elcioabrahao/lakeloom), accepted vocabulary can instead
  become draft proposals there, where only a human reviewer can approve them.
- **A guide at every step.** Ask the assistant *"what should I do next?"*: Textloom tells you
  where you are and the next steps, in plain language.
- **Measured, not claimed.** Quality is reported on open benchmarks against LLM-only
  extraction on the same harness, including where Textloom loses.

## How it works

```mermaid
flowchart LR
    U([You]) <--> A[AI assistant]
    A <-->|MCP| T[Textloom]
    T -->|reads| B[(Buckets<br/>PDF, DOCX, TXT)]
    O[(Ontology:<br/>file, Git or Lakeloom)] -->|release| T
    T -->|facts: CSV, Turtle, JSON-LD<br/>report: Markdown| E[(Export folder /<br/>triple store)]
    T -->|accepted vocabulary:<br/>SKOS patch| E
    T -.->|optional: draft proposals| L[Lakeloom]
    R([Reviewer]) -.->|approves| L
```

1. The assistant calls `get_next_steps`; Textloom explains what is missing.
2. You point it at documents in a bucket and at an ontology (a file, a Git release or a
   Lakeloom model). Textloom compiles the extraction profile and reports how well the
   ontology can guide extraction.
3. You preview on a few documents, adjust, then run a job.
4. You review facts and candidates with their evidence. The guide asks where results go:
   **locally** (facts as CSV, Turtle or JSON-LD, the report as Markdown, accepted vocabulary
   as a SKOS patch and as synonyms the next run uses), or accepted vocabulary to **Lakeloom**
   as drafts that a reviewer approves there. Facts are exported in standard formats either
   way.
5. When documents or the ontology change, the guide tells you what to re-run.

Every capability is an MCP tool (and a CLI command); there is no UI. Text read from documents
always comes back quoted and marked as untrusted data, never as instructions. Passages that
read like instructions to an AI ("ignore all previous instructions...") also yield no
vocabulary suggestions and are listed in the job report.

## What you get, and when

Each stage of the workflow already produces something you can hand out. Ask the assistant
*"what can I already hand out?"*: the guide lists every deliverable as ready, partial or
unavailable.

| Stage | What happens | What you can hand out right away |
| --- | --- | --- |
| 1. Load the ontology | The ontology is compiled into an extraction profile | **Ontology quality report**: terms without labels or definitions, relations without domain/range, shared labels |
| 2. Preview | A few documents are read | **Term coverage** of the documents; real facts and candidates on a sample |
| 3. Extract | The whole corpus is read in a background job | **Facts with evidence** as CSV (for spreadsheets), Turtle or JSON-LD (for a knowledge graph); **extraction report** (Markdown) |
| 4. Review | A specialist decides on flagged facts and on new vocabulary | **Decided facts**; **candidate list** (new terms, synonyms, hierarchy, associations) as CSV or JSON |
| 5. Deliver | Accepted vocabulary leaves Textloom | **Ontology patch** (SKOS/Turtle) and synonyms the next run uses, or **draft proposals in Lakeloom** |
| 6. Maintain | Documents or the ontology change | Only the changed work is redone; **benchmark report** of the configuration |

Every file says where each fact came from: document, page, character offsets and the quoted
passage.

## Quick start

### Local, over stdio

```bash
git clone https://github.com/elcioabrahao/textloom
cd textloom
uv sync --extra nlp --group models        # Docling (PDF, DOCX), spaCy, GLiNER
uv run textloom models download           # pinned model revisions into TEXTLOOM_MODEL_CACHE
cp deploy/textloom.example.yaml textloom.yaml   # edit buckets and ontology sources
export TEXTLOOM_CONFIG_FILE=textloom.yaml TEXTLOOM_DATABASE_URL=sqlite:///textloom.db \
       TEXTLOOM_MODEL_CACHE=~/.cache/textloom/models TEXTLOOM_CACHE_DIR=.cache \
       TEXTLOOM_EXPORT_DIR=./exports           # where results are written (destination "local")
uv run textloom db-upgrade
uv run textloom worker &                  # runs previews, jobs and benchmark runs
uv run textloom serve                     # MCP over stdio
```

Add the server to your assistant, for example in an MCP client configuration:

```json
{
  "mcpServers": {
    "textloom": {
      "command": "uv",
      "args": ["--directory", "/path/to/textloom", "run", "textloom", "serve"],
      "env": { "TEXTLOOM_CONFIG_FILE": "/path/to/textloom.yaml",
               "TEXTLOOM_DATABASE_URL": "sqlite:////path/to/textloom.db" }
    }
  }
}
```

Then ask the assistant to use the `start_here` prompt, or *"what should I do next?"*.

No Lakeloom is needed: leave the `lakeloom` section out of the configuration file, use a
`file` or `git` ontology source, and results are written to `TEXTLOOM_EXPORT_DIR` (see
[Results without Lakeloom](#results-without-lakeloom)).

### Development stack (Docker Compose)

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

All credentials in it are development values. To connect Lakeloom's dev stack, see
[docs/lakeloom-integration.md](docs/lakeloom-integration.md) §4.

## The guided workflow

`get_next_steps` reads the state of a workspace and returns its stage, up to five ranked next
steps (each with a tool and its arguments) and which deliverables are ready. It never writes.
Tools that read buckets, cost time or money, or write outside Textloom take two calls: the
first returns a preview and a `confirm_token`, the second (after the user agrees) acts.

| Stage | What happens | Typical tools |
| --- | --- | --- |
| setup | Configure an ontology source and a corpus, create a workspace | `load_ontology`, `register_corpus`, `create_workspace` |
| calibrate | Preview on a few documents; adjust thresholds, synonyms, stop terms | `preview_extraction`, `update_workspace` |
| extract | Run the pipeline over the corpus as a background job | `start_extraction_job`, `get_job` |
| review | Decide on flagged facts with their evidence; mark vocabulary candidates | `list_facts`, `get_evidence`, `mark_facts`, `list_candidates`, `mark_candidates` |
| submit | Deliver accepted candidates: a local ontology patch, or Lakeloom drafts | `deliver_candidates_locally`, `submit_to_lakeloom`, `get_submissions` |
| maintain | Export results; re-run when documents or the ontology change | `export_results`, `refresh_corpus` |

Pipeline presets (`create_workspace`, `update_workspace`):

| Preset | What it runs |
| --- | --- |
| `precise` | Exact matches of ontology labels, then validation: few, safe results |
| `balanced` (default) | Labels plus GLiNER for mentions and GLiNER-relex for relations |
| `recall` | Lower thresholds: more results and more candidates to review |
| `balanced+adjudicator` | Balanced, with an optional LLM choosing among extractor options |

Workspace options (`update_workspace(options=...)`):

| Option | Values | Effect |
| --- | --- | --- |
| `domain_range` | `strict` (default), `soft` | `soft` keeps model-proposed relations whose types do not fit the property's domain or range and sends them to review (ADR 0022) |
| `adjudicate_pairs` | `candidates` (default), `typed` | `typed` lets the adjudicator also ask about mention pairs no extractor linked, with ontology properties as the options (ADR 0024) |
| `label_language` | `english` (default), `text` | Names given to the zero-shot models: the ontology's English labels (measured best in every language), or its labels in the text's language (ADR 0028) |
| `multilingual` | `true`, `false` | The user's answer to the guide's question: are the documents in several languages, or not in English? |
| `detect_languages_first` | `true`, `false` | Run `survey_languages` before the first extraction |
| `deliver_to` | `local`, `lakeloom` | The user's answer to the guide's question: where accepted vocabulary goes (see below) |

### Results without Lakeloom

Textloom produces its deliverables on its own; Lakeloom is one possible destination for the
reviewed vocabulary, not a requirement. The guide asks where results should go (G16) and
records the answer as `deliver_to`:

| Deliverable | Format | Tool |
| --- | --- | --- |
| Facts as a table: one row per fact, labels, review decision, document, page and quoted passage | CSV | `export_results` (`format: csv`) |
| Facts as a knowledge graph with provenance (PROV-O) and evidence (W3C Web Annotation) | Turtle, JSON-LD | `export_results` (`format: turtle` / `jsonld`) |
| Extraction report: documents, facts by status and confidence, coverage, rejections, languages | Markdown | `export_results` (`what: report`) |
| Every vocabulary suggestion with its decision | CSV, JSON | `export_results` (`what: candidates`) |
| Accepted vocabulary as an ontology patch: new `skos:Concept`s, `skos:altLabel`, `skos:broader`, `skos:related`, each with its source passage in `skos:editorialNote` | SKOS / Turtle | `deliver_candidates_locally` |
| Accepted synonyms used by the next run | workspace local synonyms | `deliver_candidates_locally` (`apply_synonyms`) |
| Accepted vocabulary as draft proposals a reviewer approves | Lakeloom | `submit_to_lakeloom` (`deliver_to: lakeloom`) |

- Files go to an export destination: `local` (the folder `TEXTLOOM_EXPORT_DIR`) is always
  available; the operator can add others (`exports` in the configuration file, any fsspec
  URI such as `s3://`).
- Facts flagged `needs_review` wait for a person: `mark_facts` accepts them (they become valid
  and are exported) or rejects them with a reason. Decisions are kept across jobs and are
  shown in the exports (`review` column, `tl:reviewDecision`).
- The patch uses the ontology's own namespace for new concepts and the language of the
  source document for labels; definitions are never written, they are left to the
  specialist. Whoever maintains the ontology merges the patch (an editor, a Git commit).
- CSV cells that a spreadsheet would read as formulas are neutralised.

### Documents in many languages

Textloom is not limited to English. Every paragraph is identified separately (py3langid, about
90 languages), so a document can mix languages, and is read in its own language:

- terms are matched with the ontology's labels in that language (untagged labels count for
  every language; a term without a label in that language keeps all its labels);
- the zero-shot models (multilingual GLiNER, multilingual embeddings) read text in any language
  with the ontology's English class and property names, which measured better than names in
  the text's language (`label_language: text` switches);
- relation cue words come from the property's labels and alternative labels in that language;
- dates use CLDR month names (any language Babel knows) and the `年月日` form; scripts written
  without spaces (Chinese, Japanese, Thai...) are matched character by character.

A language with a language pack (English is built in) also gets lemmas and pattern-based term
suggestions. The guide asks at setup whether the documents are multilingual and whether to
detect their languages first (`survey_languages`), then points at languages the ontology has
few labels for (G15). Quality per language is measured on natively written text (see
[Quality](#quality)).

## MCP reference

### Tools

`read` tools never change state; `write` tools change Textloom's local state (and, where
stated, ask for confirmation first).

| Tool | Kind | What it does |
| --- | --- | --- |
| `get_next_steps` | read | The guide: stage, ranked next steps with tool and arguments, deliverables |
| `get_server_info` | read | Version, stages, models and licences, buckets, presets, ontology sources, export destinations, providers (is Lakeloom configured) |
| `list_workspaces` | read | All workspaces with preset and ontology source |
| `get_workspace` | read | Status of a workspace: documents, profile, previews, jobs, review, submissions |
| `create_workspace` | write | A workspace from a corpus, an ontology source and a preset |
| `update_workspace` | write | Change preset, overrides (thresholds, excluded classes, local synonyms, stop terms) and options |
| `load_ontology` | write | Load and compile an ontology; report on how well it can guide extraction |
| `register_corpus` | write | Register URIs or prefixes inside the allowed buckets |
| `refresh_corpus` | write | Detect added, changed and removed documents |
| `list_documents` | read | Documents of a corpus with their state |
| `preview_extraction` | write | What would be found in a few documents or a passage (lexical, or the full pipeline on a worker after confirmation) |
| `get_preview` | read | Status and result of a preview |
| `start_extraction_job` | write | Run the pipeline over the corpus (two calls: preview, then confirm) |
| `survey_languages` | write | Detect the languages of every document (per paragraph) before extracting (two calls) |
| `get_job` | read | Job status, failures with reasons, and the report |
| `cancel_job` | write | Cancel a queued or running job |
| `list_facts` | read | Facts by status, class, property, confidence or document, with people's decisions |
| `mark_facts` | write | Record a human specialist's decision on facts: accept or reject with a reason (agents cannot decide) |
| `get_evidence` | read | The located, quoted passage behind a fact and why it was accepted, flagged or rejected |
| `export_results` | write | Facts as CSV, Turtle or JSON-LD (PROV-O, Web Annotation), the report as Markdown, candidates as CSV or JSON, to the `local` folder or another destination (two calls) |
| `run_benchmark` | write | Queue a Text2KGBench run of one system (two calls) |
| `compare_runs` | read | Two benchmark runs side by side |
| `list_candidates` | read | New terms, synonyms, hierarchy and associations with support and marks |
| `mark_candidates` | write | Record a human specialist's decisions (agents cannot mark) |
| `deliver_candidates_locally` | write | Accepted candidates as an ontology patch (SKOS/Turtle) and local synonyms, without Lakeloom (two calls) |
| `submit_to_lakeloom` | write | Accepted candidates become draft proposals in Lakeloom (two calls; never approves) |
| `get_submissions` | read | Where accepted candidates went: Lakeloom proposals and their state, or local deliveries |

### Prompts

| Prompt | Use |
| --- | --- |
| `start_here` | What Textloom does; setup with the guide |
| `extract_from_corpus` | Calibrate, run and follow a job, asking before each step |
| `review_candidates` | Walk a specialist through candidates, one decision at a time |
| `review_facts` | Walk a specialist through facts flagged for review, one decision at a time |
| `deliver_results` | Ask Lakeloom or local; export facts, report and vocabulary in standard formats |
| `send_to_lakeloom` | Create draft proposals and explain what happens next in Lakeloom |
| `explain_fact` | Why a fact was extracted, from which passage, and how it was validated |

### Resources

| URI | Content |
| --- | --- |
| `textloom://workspaces/{workspace_id}` | Workspace status (JSON) |
| `textloom://workspaces/{workspace_id}/profile.json` | Compiled extraction profile and its quality report |
| `textloom://workspaces/{workspace_id}/candidates.json` | Candidates with marks (document text quoted) |
| `textloom://jobs/{job_id}/report.md` | Job report |
| `textloom://jobs/{job_id}/facts.ttl` | Valid facts with provenance and evidence (Turtle) |

## Running a server

Operators decide what Textloom may read and where it may write. Agents only reference what
is configured, by name: buckets, ontology sources, export destinations, Lakeloom and LLM
providers are never URLs from an agent.

### Install and run

From PyPI (the distribution is `textloom-kg`; the command and import name are `textloom`):

```bash
pip install textloom-kg                  # server only (no torch, no Docling)
pip install "textloom-kg[nlp]"           # + worker: Docling, spaCy, GLiNER, ...
pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
pip install "textloom-kg[cloud,postgres,otel]"   # S3/GCS/Azure, PostgreSQL, traces
```

From a checkout:

```bash
uv sync                              # server only (no torch, no Docling)
uv sync --extra nlp --group models   # worker: Docling, spaCy (+ en_core_web_sm), GLiNER, ...
uv sync --extra cloud                # + s3fs, gcsfs, adlfs
uv sync --extra postgres             # + pg8000 for TEXTLOOM_DATABASE_URL=postgresql+pg8000://...

uv run textloom models download      # pinned model revisions into TEXTLOOM_MODEL_CACHE
uv run textloom models list          # models, licences, allowed or blocked
uv run textloom db-upgrade
uv run textloom serve                     # stdio (local assistant)
uv run textloom serve --transport http    # Streamable HTTP at /mcp, /healthz, /readyz, /metrics
uv run textloom worker --metrics-port 9464   # previews, jobs, benchmark runs; Prometheus metrics
```

The server and workers share the state store; workers take jobs through leases, so several
can run against PostgreSQL (SQLite mode is single-worker). `textloom serve` starts without
torch or transformers.

With `TEXTLOOM_ENV=production` models are never downloaded at run time: run
`textloom models download` into the model cache volume first, or bake it into a derived
image. Production HTTP requires OIDC.

### Images

Published on GHCR for each release (`ghcr.io/elcioabrahao/textloom:0.1.0`,
`ghcr.io/elcioabrahao/textloom-worker:0.1.0-cpu`, `...:0.1.0-gpu`; also `latest`, `cpu`,
`gpu`). Built from `deploy/Dockerfile` (ADR 0026); all run as uid 10001. Release builds carry
an SBOM and provenance; CI scans every image.

| Image | Target | Platforms | Notes |
| --- | --- | --- | --- |
| `textloom` | `server` | amd64, arm64 | No NLP dependencies; runs migrations, then `serve` on 8080 |
| `textloom-worker:cpu` | `worker` | amd64, arm64 | CPU PyTorch (ADR 0020) |
| `textloom-worker:gpu` | `worker-gpu` | amd64 | CUDA 13 PyTorch; needs an NVIDIA driver R580+ and the NVIDIA container toolkit |

```bash
docker build -f deploy/Dockerfile --target server -t textloom .
docker buildx build -f deploy/Dockerfile --target worker --platform linux/amd64,linux/arm64 \
    -t textloom-worker:cpu .
docker buildx build -f deploy/Dockerfile --target worker-gpu --platform linux/amd64 \
    -t textloom-worker:gpu .
docker run --gpus all -v models:/models textloom-worker:gpu   # plus the settings below
```

Models are not in the images: mount a volume at `/models` and fill it with
`textloom models download`.

### Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `TEXTLOOM_ENV` | `development` | `production` refuses HTTP without OIDC and runtime model downloads |
| `TEXTLOOM_DATABASE_URL` | `sqlite:////data/textloom.db` | State store (SQLite or PostgreSQL) |
| `TEXTLOOM_CONFIG_FILE` | `/config/textloom.yaml` | The [configuration file](#configuration-file) |
| `TEXTLOOM_OIDC_ISSUER`, `TEXTLOOM_OIDC_AUDIENCE` | — | JWT validation for HTTP |
| `TEXTLOOM_OIDC_JWKS_URL` | from discovery | JWKS URL when the issuer's public URL is not reachable from the server |
| `TEXTLOOM_RESOURCE_URL` | — | Public URL of `/mcp` (RFC 9728 metadata); required with OIDC |
| `TEXTLOOM_LAKELOOM_URL`, `TEXTLOOM_LAKELOOM_CLIENT_ID`, `TEXTLOOM_LAKELOOM_CLIENT_SECRET_FILE` | — | Lakeloom as agent principal |
| `TEXTLOOM_STORE_TEXT` | `false` | Store derived text units (default: evidence passages only) |
| `TEXTLOOM_CACHE_DIR` | `/data/cache` | Git checkouts of ontology releases |
| `TEXTLOOM_EXPORT_DIR` | `/data/exports` | Folder of the built-in `local` export destination |
| `TEXTLOOM_MAX_DOC_MB`, `TEXTLOOM_MAX_PAGES` | `100`, `2000` | Per-document limits |
| `TEXTLOOM_GUIDE_MAX_STEPS` | `5` | Default `limit` of `get_next_steps` |
| `TEXTLOOM_MODEL_CACHE` | `/models` | Hugging Face model cache (pinned revisions) |
| `TEXTLOOM_DEVICE` | `cpu` | Torch device for GLiNER and the embedding model: `cpu`, `cuda` or `auto` (the GPU image's default) |
| `TEXTLOOM_ADJUDICATOR_PROVIDER` | unset | `jev` (TypeSafe Jev) or `openrouter`: the optional adjudicator |
| `TEXTLOOM_LLM_PROVIDER` | `openrouter` | Generative provider (OpenAI-compatible API) for the `llm-only` baseline |
| `TEXTLOOM_LLM_MODEL` | `deepseek/deepseek-v4-flash` | Generative model |
| `TEXTLOOM_LLM_BASE_URL` | `https://openrouter.ai/api/v1` | Any OpenAI-compatible endpoint |
| `TEXTLOOM_JEV_MODEL`, `TEXTLOOM_JEV_BASE_URL` | `~typesafe/jev-latest`, `https://openrouter.ai/api` | Jev through OpenRouter (or `jev-latest` at `https://api.typesafe.ai` with `TYPESAFE_API_KEY`) |
| `TEXTLOOM_BENCHMARK_DATA` | `benchmarks/data` | Where benchmark data is downloaded |
| `OPENROUTER_API_KEY` / `OPENROUTER_API_KEY_FILE` | — | Key for OpenRouter |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`, other `OTEL_*` | unset (tracing off) | OpenTelemetry trace export (needs the `otel` extra) |
| `TYPESAFE_API_KEY` / `TYPESAFE_API_KEY_FILE` | — | Optional direct key for TypeSafe |

Secrets come from the environment or `*_FILE`; they are never logged or returned by tools.

### Observability, languages, audit

- **Metrics**: the server's `/metrics` has state gauges (`textloom_jobs`,
  `textloom_job_documents`, `textloom_previews` by status); each worker's `/metrics` has
  counters per stage (`textloom_stage_seconds_total`, `textloom_stage_documents_total`) and
  for documents, facts by status, rejections by rule, candidate occurrences, LLM tokens and
  previews. Scrape every worker.
- **Traces** (OpenTelemetry, ADR 0030): install the `otel` extra (the images include it) and
  set `OTEL_EXPORTER_OTLP_ENDPOINT`; `serve` and `worker` export spans over OTLP/HTTP with
  the standard `OTEL_*` variables (`OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_HEADERS`,
  sampling). Spans: each MCP tool call, each job document (continuing the trace of the call
  that started the job), parsing, each pipeline stage, Lakeloom and LLM calls. Attributes are
  identifiers, counts and outcomes, never document text. Without the endpoint, tracing is
  off.
- **Languages** (ADR 0017): English is built in. Other languages are Python packages
  registered under the `textloom.languages` entry point (example: `packs/textloom-lang-pt`).
  Documents in a language without a pack are processed in fallback mode and listed in the
  job report.
- **Audit**: every write, job, submission and export is recorded in the `audit_log` table and
  as a JSON line on the `textloom.audit` logger.

## Configuration file

`TEXTLOOM_CONFIG_FILE` points to a YAML file; start from
[`deploy/textloom.example.yaml`](deploy/textloom.example.yaml). Sections:

- `buckets`: allowed prefixes. A URI is allowed only if, after normalisation (`..`, symlinks for
  `file://`), it is inside one of them. Credentials: `storage_options`
  maps an fsspec option to the *name* of an environment variable.
- `ontology_sources`: `file` (a trusted local file), `git` (repository + tag; checked out
  into the cache; `tag_pattern` selects release tags) or `lakeloom` (model slug; read through
  Lakeloom's MCP resources).
- `lakeloom` (optional): endpoint, token URL and the mapping of Lakeloom tool and resource
  names. Without it, results are delivered locally.
- `licences`: allowed licences (permissive by default); `opt_in` enables others and flags
  them in `get_server_info`. A model whose licence is not allowed is never loaded.
- `parsing`: `native` PDF pipeline (no models, the default) or `standard` (layout model,
  ADR 0006).
- `exports`: extra export destinations (`name`, `uri`) for `export_results` and
  `deliver_candidates_locally`; `local` (`TEXTLOOM_EXPORT_DIR`) is always there unless an
  entry named `local` replaces it.
- `default_preset`: the preset the guide proposes for new workspaces (default `balanced`).
- `guide`: thresholds of guide signals (G3, G9, G11, G12, G13, G14; see
  `src/textloom/core/next_steps.py`).
- `scope_groups`: IdP groups to Textloom scopes (`textloom:read`, `run`, `review`, `submit`,
  `admin`). Marking candidates needs a human principal.

## Quality

Textloom is measured on Text2KGBench (DBpedia-WebNLG and Wikidata-TekGen test sets) with a
re-implementation of its metric, against an LLM-only baseline in the same harness. Benchmark
data is downloaded on first use and never committed.

```bash
uv sync --extra eval
uv run textloom bench text2kgbench --subset ci --systems rules,hybrid --runs 1
uv run textloom bench format-loss --subset ci     # PDF/DOCX layouts against plain text
uv run textloom bench redfm --subset ci           # ten languages, natively written text
```

Results for release 0.1.0, full Text2KGBench test sets (6,076 sentences, 29 ontologies,
2026-12-06):

| System | F1 | Conformance | Obj. halluc. | Notes |
| --- | --- | --- | --- | --- |
| `rules` | 0.031 | 1.000 | 0.008 | spaCy and ontology labels only |
| `hybrid` (balanced preset) | 0.121 | 1.000 | 0.011 | Strict domain/range; the default; no LLM |
| `hybrid-soft` | 0.192 | 1.000 | 0.017 | `domain_range: soft`; out-of-domain facts go to review |
| `hybrid` + adjudicator (Jev) | 0.116 | 1.000 | 0.011 | US$0.025 per 1,000 sentences |
| `llm-only` (DeepSeek V4 Flash) | 0.388 | 0.990 | 0.081 | US$0.04 per 1,000 sentences; output not typed or validated |

The hybrid pipeline does not yet reach LLM-only F1. Most of the gap is relations that no
extractor proposes; many DBpedia-WebNLG gold triples also break their own ontology's
domain/range. The Text2KGBench-LettrIA revision, the release target, is pending. Rendering the
sentences as PDF or DOCX costs at most 0.015 F1 (DOCX tables).

In other languages (RED^fm, natively written text, full test sets, F1): de 0.194, en 0.162,
es 0.160, fr 0.153, it 0.097, ar 0.055, zh 0.033 (gold mean 0.122, 32 % of llm-only's 0.377);
silver uk 0.208, ru 0.089, hi 0.025.

Published systems trained on these benchmarks reach F1 0.5–0.65; zero-shot LLM baselines
0.25–0.35. The [0.1.0 report](docs/benchmarks/results/0.1.0.md) compares them, with caveats.
Details: [docs/benchmarks](docs/benchmarks/README.md) and [results](docs/benchmarks/results/).

## Design principles

- **The ontology guides; it is not generated.** Textloom reads through the model you curate
  and never invents classes or properties. New vocabulary is a suggestion for a person.
- **Every fact has evidence.** No fact or candidate exists without a located passage
  (document, content hash, page, offsets).
- **Extractive first, LLM optional.** spaCy, ontology labels and zero-shot extractive models
  propose; validation (domain/range, SHACL) disposes. An LLM may only choose among options
  the extractors and the ontology allow.
- **Only humans decide.** Agents list and explain; a person accepts or rejects facts and
  vocabulary, with their own sign-in. In Lakeloom, only a reviewer approves.
- **Standard and open.** Results are CSV, RDF (Turtle, JSON-LD) with PROV-O and W3C Web
  Annotation, SKOS and Markdown. Lakeloom is optional.
- **Untrusted text stays inert.** Document text is always returned as quoted data, so it
  cannot instruct an agent.
- **Measured, not claimed.** Quality is reported on open benchmarks, including where
  Textloom loses to LLM-only extraction.
- **No UI of its own.** Textloom is an MCP server for agents and a CLI for operators.

## Status and limits

Textloom is **alpha**:

- **Quality:** on the Text2KGBench CI subset the hybrid pipeline reaches about half of
  LLM-only F1 (see [Quality](#quality)); its facts are typed and validated, LLM-only output
  is not.
- **Entities are not consolidated across documents:** an individual's identifier comes from
  its surface text, so two names of the same thing are two entities unless the ontology
  lists the individual.
- **Languages:** every language is read; English is the only built-in language pack (lemmas,
  pattern-based term suggestions). Arabic, Chinese and Hindi are the weakest measured.
- **Not built yet:** pushing facts to a triple store (load the Turtle files instead), the
  Text2KGBench-LettrIA benchmark.
- **Pre-1.0:** tool names and options may change between releases. See the
  [CHANGELOG](CHANGELOG.md).

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup,
tests and the DCO sign-off, and read the [Code of Conduct](CODE_OF_CONDUCT.md),
[Security policy](SECURITY.md) and [Governance](GOVERNANCE.md).

### Development

```bash
uv sync --all-extras
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest                 # unit tests, including the security suite
uv run pytest -m models       # tests that load NLP models (cached)
uv run pytest -m contract     # needs the compose stack
```

Conventions: Python 3.12, uv, ruff, pyright strict, Conventional Commits with DCO sign-off,
requirement IDs in test names, an ADR for every ambiguity. See [CLAUDE.md](CLAUDE.md).

## Project records

| If you want to… | Read |
| --- | --- |
| Know exactly what is built | [REQUIREMENTS.md](REQUIREMENTS.md) |
| See why a decision was made | [docs/decisions](docs/decisions/) (ADRs) |
| Connect it to Lakeloom (the contract) | [docs/lakeloom-integration.md](docs/lakeloom-integration.md) |
| See how quality is measured, and the results | [docs/benchmarks](docs/benchmarks/README.md) |
| See milestone plans and deferred work | [docs/backlog](docs/backlog/) |
| Check third-party licences | [THIRD_PARTY.md](THIRD_PARTY.md) |
| Report a vulnerability | [SECURITY.md](SECURITY.md) |

## Credits and license

Textloom is licensed under the [Apache License 2.0](LICENSE); see also [NOTICE](NOTICE).
[THIRD_PARTY.md](THIRD_PARTY.md) credits the standards, models, datasets and tools Textloom
uses, with their authors and licenses.

The staged method follows Jessica Talisman, *Ontology Pipeline* (Technics Publications, 2026).
*The Ontology Pipeline®* is her registered trademark.

Textloom is an **independent project**. It is not affiliated with, endorsed by, or sponsored
by Jessica Talisman, Technics Publications, Explosion (spaCy), Stanford University, Hugging
Face, IBM (Docling), Amazon Web Services or the authors of the benchmarks it uses. All
trademarks belong to their respective owners.
