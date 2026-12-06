# Third-party components

Every library, model and dataset Textloom uses, with its licence (NFR-OSS-02, ADR 0003).
Library licences were read from the installed package metadata on 2026-11-29; model
licences from the model card on Hugging Face. Re-verify when versions change.

## Libraries — server (core install)

| Package | Version | Licence |
| --- | --- | --- |
| mcp (MCP Python SDK), mcp-types | 2.3.0 | MIT |
| httpx2 (used by the MCP SDK transport) | 2.16.2 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.3 | MIT |
| PyYAML | 6.0.4 | MIT |
| SQLAlchemy | 2.1.9 | MIT |
| alembic | 1.20.1 | MIT |
| rdflib | 7.6.0 | BSD-3-Clause |
| fsspec | 2026.9.0 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| PyJWT (with cryptography) | 2.15.1 | MIT (cryptography: Apache-2.0 OR BSD-3-Clause) |
| typer | 0.27.3 | MIT |
| uvicorn | 0.55.0 | BSD-3-Clause |
| starlette | 1.10.0 | BSD-3-Clause |
| py3langid (language identification, bundled langid.py model; ADR 0028) | 0.4.0 | BSD-3-Clause |
| numpy (py3langid dependency) | 2.5.5 | BSD-3-Clause |

## Libraries — worker extra `textloom-kg[nlp]`

| Package | Version | Licence |
| --- | --- | --- |
| docling, docling-core, docling-parse, docling-ibm-models | 2.154.0 / 2.108.0 / 7.28.0 / 4.0.5 | MIT |
| torch (pulled by Docling; CPU build on Linux, ADR 0020) | 2.15.0 | BSD-3-Clause and bundled permissive licences |
| torchvision (pulled by Docling; CPU build on Linux) | 0.29.2 | BSD-3-Clause |
| spacy | 3.8.18 | MIT |
| gliner | 0.2.30 | Apache-2.0 |
| sentence-transformers | 6.3.0 | Apache-2.0 |
| transformers, huggingface-hub (pulled by gliner / sentence-transformers) | 5.22.2 / 2.5.0 | Apache-2.0 |
| pyshacl | 0.40.2 | Apache-2.0 |
| rapidfuzz | 3.14.6 | MIT |
| Babel (CLDR month names for languages without a pack; ADR 0028) | 2.19.0 | BSD-3-Clause (CLDR data: Unicode License v3) |

## Libraries — optional extras

| Package | Extra | Version | Licence |
| --- | --- | --- | --- |
| nltk (Porter stemmer for benchmark metrics) | `eval` | 3.10.4 | Apache-2.0 |
| pg8000 (Postgres driver; chosen over LGPL psycopg) | `postgres` | 1.31.8 | BSD-3-Clause |
| scramp (pg8000 dependency) | `postgres` | 1.5.0 | MIT-0 |
| asn1crypto (scramp dependency) | `postgres` | 1.5.1 | MIT |
| opentelemetry-api, opentelemetry-sdk, opentelemetry-exporter-otlp-proto-http (traces, ADR 0030) | `otel` | 1.46.1 | Apache-2.0 |
| opentelemetry-proto, opentelemetry-exporter-otlp-proto-common | `otel` | 1.46.1 | Apache-2.0 |
| opentelemetry-semantic-conventions, opentelemetry-exporter-http-transport, opentelemetry-exporter-otlp-common | `otel` | 0.67b1 | Apache-2.0 |
| protobuf (OTLP encoding) | `otel` | see `uv.lock` | BSD-3-Clause |
| googleapis-common-protos (OTLP dependency) | `otel` | see `uv.lock` | Apache-2.0 |

## Libraries — cloud extra `textloom-kg[cloud]`

| Package | Version | Licence |
| --- | --- | --- |
| s3fs | 2026.9.0 | BSD-3-Clause |
| gcsfs | 2026.10.1 | BSD-3-Clause |
| adlfs | 2026.8.0 | BSD-3-Clause |

## Development only (not distributed)

| Package | Licence |
| --- | --- |
| pytest, pytest-cov, ruff, pyright | MIT |
| pytest-asyncio | Apache-2.0 |
| hypothesis | MPL-2.0 (test-time only; not shipped) |
| reportlab (fixture generation; format-loss test, `eval` extra) | BSD-3-Clause |
| python-docx (fixture generation; format-loss test, `eval` extra; also a Docling dependency) | MIT |

## Container images of the dev stack (`deploy/`, not distributed)

Licences read on 2026-12-05 from each project's repository. Pulled at run time by Docker;
Textloom does not redistribute them.

| Image | Licence | Role |
| --- | --- | --- |
| `python:3.12.16-slim` | PSF-2.0 (Python), Debian packages under their own licences | base of the Textloom images |
| `ghcr.io/astral-sh/uv:0.13.7` | MIT OR Apache-2.0 | build-time installer |
| `postgres:16-alpine` | PostgreSQL License | state store |
| `chrislusf/seaweedfs:4.50` | Apache-2.0 | S3-compatible object store (ADR 0019) |
| `quay.io/keycloak/keycloak:26.8.2` | Apache-2.0 | OIDC issuer of the dev realm |

## Models (model registry: `src/textloom/models_registry.py`)

| Key | Hub ID @ revision | Licence | Default | Used by |
| --- | --- | --- | --- | --- |
| docling-layout-heron | docling-project/docling-layout-heron @ 8f39ad3c… | Apache-2.0 | allowed; loaded only with `parsing.pdf_pipeline: standard` | PDF layout |
| docling-tableformer | docling-project/docling-models @ 21993208… | Apache-2.0 AND CDLA-Permissive-2.0 | **opt-in** (CDLA-Permissive-2.0 is not in the default list) | PDF tables |
| gliner-multi | urchade/gliner_multi-v2.1 @ 443d26d6… | Apache-2.0 | allowed | zero-shot mentions |
| mdeberta-v3-base | microsoft/mdeberta-v3-base @ a0484667… | MIT | allowed | tokenizer/config of gliner-multi (transitive) |
| gliner-relex-base | knowledgator/gliner-relex-base-v1.0 @ e6a88004… | Apache-2.0 | allowed (default relations) | relations |
| gliner-relex-large | knowledgator/gliner-relex-large-v1.0 @ 4aedc922… | Apache-2.0 | allowed (option) | relations |
| minilm-multilingual | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 @ e8f8c211… | Apache-2.0 | allowed | linking by embeddings |
| spacy-en-sm | spaCy `en_core_web_sm` 3.8.0 (wheel) | MIT | allowed | linguistic (English) |
| spacy-pt-sm | spaCy `pt_core_news_sm` 3.8.0 | CC-BY-SA-4.0 | **not installed**; registered only by the example `textloom-lang-pt` pack (`packs/`), then **opt-in** (ADR 0011, 0017) | linguistic (Portuguese) |

The default PDF pipeline (`native`) loads **no model** (ADR 0006). Licences were read from
each model card's metadata on 2026-11-29 (ADR 0010).

Never imported or shipped: Stanford CoreNLP (GPL); GLiREL weights (CC BY-NC-SA); GLiNER
v0/v1 weights (CC BY-NC). See ADR 0003.

## Hosted model services (optional, never in the default configuration)

| Service | Model | Weights | Use |
| --- | --- | --- | --- |
| OpenRouter (OpenAI-compatible API) | `deepseek/deepseek-v4-flash` | open, MIT (`deepseek-ai/DeepSeek-V4-Flash`) | `llm-only` benchmark baseline; optional adjudicator |
| TypeSafe (through OpenRouter or api.typesafe.ai) | Jev (`~typesafe/jev-latest`) | proprietary (hosted) | optional adjudicator |

Calls are made only when an operator configures a provider and a key (ADR 0015).

## Data

| Dataset | Licence | Where |
| --- | --- | --- |
| Cigars ontology 2.1.0 (Elcio Abrahão) | CC BY 4.0 | `tests/fixtures/ontology/cigars-2.1.0/` (copy) and `cigars-slice*.ttl` (subset) |
| Fixture documents and gold file | CC BY 4.0 (written for this project) | `tests/fixtures/docs/`, `tests/fixtures/gold.json` |
| RED^fm (Babelscape, revision `eae75dc9`) and SRED^fm (revision `2732d283`, Russian and Hindi test files) | CC BY-SA 4.0 | downloaded by `benchmarks/fetch_redfm.py`; never committed (ADR 0012, ADR 0028) |
| Ukrainian Wikipedia article intros (pinned revisions in `benchmarks/ontologies/uk-silver-manifest.json`) | CC BY-SA 4.0 | downloaded by `benchmarks/build_uk_silver.py`; never committed |
| Wikidata labels, aliases and descriptions of 32 properties and 10 classes | CC0 1.0 | `benchmarks/ontologies/redfm-wikidata.ttl` (built by `scripts/build_redfm_ontology.py`) |
| Text2KGBench (commit `50a3d255`) | code Apache-2.0; data CC BY 4.0, derived from TekGen (CC BY-SA 2.0) and WebNLG 3.0 (**CC BY-NC-SA 4.0**) | downloaded by `benchmarks/fetch_text2kgbench.py`; never committed (ADR 0012) |
