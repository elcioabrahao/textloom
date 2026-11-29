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

## Libraries — worker extra `textloom[nlp]`

| Package | Version | Licence |
| --- | --- | --- |
| docling, docling-core, docling-parse, docling-ibm-models | 2.154.0 / 2.108.0 / 7.28.0 / 4.0.5 | MIT |
| torch (pulled by Docling) | 2.15.0 | BSD-3-Clause and bundled permissive licences |

## Libraries — cloud extra `textloom[cloud]`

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
| reportlab (fixture generation) | BSD-3-Clause |
| python-docx (fixture generation; also a Docling dependency) | MIT |

## Models (model registry: `src/textloom/models_registry.py`)

| Key | Hub ID @ revision | Licence | Default | Used by |
| --- | --- | --- | --- | --- |
| docling-layout-heron | docling-project/docling-layout-heron @ 8f39ad3c… | Apache-2.0 | allowed; loaded only with `parsing.pdf_pipeline: standard` | PDF layout |
| docling-tableformer | docling-project/docling-models @ 21993208… | Apache-2.0 AND CDLA-Permissive-2.0 | **opt-in** (CDLA-Permissive-2.0 is not in the default list) | PDF tables |

The default PDF pipeline (`native`) loads **no model** (ADR 0006).

Never imported or shipped: Stanford CoreNLP (GPL); GLiREL weights (CC BY-NC-SA); GLiNER
v0/v1 weights (CC BY-NC). See ADR 0003.

## Data

| Dataset | Licence | Where |
| --- | --- | --- |
| Cigars ontology 2.1.0 (Elcio Abrahão) | CC BY 4.0 | `tests/fixtures/ontology/cigars-2.1.0/` (copy) and `cigars-slice*.ttl` (subset) |
| Fixture documents and gold file | CC BY 4.0 (written for this project) | `tests/fixtures/docs/`, `tests/fixtures/gold.json` |
| Text2KGBench | CC BY 4.0 | downloaded by script at M1; not committed |
