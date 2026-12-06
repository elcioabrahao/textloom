# Textloom — Requirements Specification

> **Audience:** Claude Code (and human contributors) implementing Textloom from scratch.
> **Status:** v0.1 draft, 2026-11-29. Owner: Elcio Abrahão.
> **Licence of the project:** Apache-2.0.
> **Working name:** "Textloom" is provisional (see §14, Q-1).

---

## 0. How to use this document (instructions for Claude Code)

1. Read the whole document, `CLAUDE.md` and the ADRs in `docs/decisions/` before writing code.
   Section 13 (milestones) defines the build order; do not jump ahead.
2. Requirement IDs (`FR-…`, `NFR-…`) are stable. Reference them in commit messages, PR
   descriptions, docstrings of the implementing module and test names
   (e.g. `test_fr_ext_04_relation_respects_domain_range`).
3. Keywords **MUST / SHOULD / MAY** follow RFC 2119.
4. **Verify external APIs and model cards before coding against them.** Library APIs (Docling,
   spaCy, GLiNER, GLiNER-relex, Stanza, pySHACL, the MCP Python SDK) and Lakeloom's MCP tool
   names change. Pin versions, read the installed package's API, and record any difference
   from this document in an ADR.
5. **Never add a model or dataset without checking its licence** on its model card or
   repository. Record it in `THIRD_PARTY.md` and in the model registry (FR-LIC-*). If the
   licence cannot be confirmed, the item stays out of the default configuration.
6. When a requirement is ambiguous, choose the simplest option that satisfies it, write an
   ADR in `docs/decisions/NNNN-title.md`, and continue. Open questions with default answers
   are listed in §14.
7. Keep the system **agent-first**: every capability must be reachable through MCP tools.
   Do not build a web UI.
8. Keep the **guided workflow** (§6.9) in sync with every new tool: a capability the guide
   cannot point to is a capability users will not find.

---

## 1. Summary

Textloom is an open-source, agent-first service that **extracts knowledge from unstructured
documents using an existing ontology as the guide for NLP tools**.

- **Input:** references to documents stored in buckets (`s3://`, `gs://`, `abfss://`,
  `file://`), plus an ontology (OWL/SKOS/SHACL) taken from a file, a Git release or a
  [Lakeloom](https://github.com/elcioabrahao/lakeloom) instance.
- **Processing:** a hybrid pipeline. Document parsing (Docling), linguistic analysis (spaCy,
  optionally Stanza), ontology-compiled lexical matching, zero-shot extractive models from
  Hugging Face (GLiNER family), entity linking and symbolic validation (domain/range, SHACL).
  An LLM is optional and only adjudicates low-confidence cases; no fact rests on free
  generation alone.
- **Output:** (a) **facts**: instances of the ontology, each with located textual evidence and
  provenance; (b) **vocabulary candidates**: new terms, synonyms, hierarchy and associative
  relations, reviewed by a person and then delivered as an ontology patch (SKOS/Turtle) or,
  optionally, sent to Lakeloom as draft proposals. Facts are exported in standard formats
  (Turtle, JSON-LD, CSV) with a Markdown report. Lakeloom is optional (ADR 0029).
- **Interface:** an MCP server (for AI assistants and agents) with a **guided workflow** that
  tells the user, step by step and in plain language, what to do next. A CLI exists for
  operators and CI. There is no UI.

The problem it addresses: tools that build semantic models from documents using only
generative models (for example the AWS Context Ontology Accelerator's unstructured path)
produce output that is hard to audit, varies between runs and often ignores the controlled
vocabulary. Textloom inverts the direction: the curated ontology guides the reading of the
text, and every fact points to the exact passage it came from.

---

## 2. Goals and non-goals

### 2.1 Goals

| ID | Goal |
| --- | --- |
| G-1 | Extract facts that conform to a given ontology from documents in buckets, each with evidence located in the text (document, page, character offsets). |
| G-2 | Propose model enrichment (terms, synonyms, hierarchy, associative relations) following the stages of the Ontology Pipeline, for human review in Lakeloom. |
| G-3 | Expose everything through MCP, with a guided workflow that leads a non-specialist from "I have documents and an ontology" to reviewed results. |
| G-4 | Measure quality on open benchmarks and publish the results, comparing against LLM-only extraction on the same harness. |
| G-5 | Run locally or in any container, without depending on a cloud provider's services. |

### 2.2 Non-goals (v1)

- A graphical interface of any kind.
- Approving ontology changes. That belongs to Lakeloom and a human reviewer.
- Inducing an ontology from nothing. A starting vocabulary is required (it may be small).
- Being a triple store or a search engine. Facts are exported.
- Audio, video, images and OCR of scanned documents (v2 and v3, see §13).
- Training large models. Fine-tuning small models (GLiNER, spaCy) is post-v1.

---

## 3. Glossary

| Term | Meaning in this document |
| --- | --- |
| **Ontology** | An OWL/SKOS model, optionally with SHACL shapes and a JSON-LD context (e.g. a Lakeloom release). |
| **Extraction profile** | A deterministic, versioned compilation of an ontology into what the pipeline needs: lexical patterns, entity labels with descriptions, relation labels with domain/range, value extractors, validation rules. Identified by a content hash. |
| **Corpus** | A named set of document URIs or prefixes inside the allowed buckets, versioned by inventory snapshot. |
| **Workspace** | The unit of work the guide reasons about: one corpus + one ontology source + one pipeline configuration + their jobs, results and review state. |
| **Pipeline** | An ordered list of configured stages (parse, linguistic, mentions, linking, relations and values, validation), declared in YAML. |
| **Job** | One asynchronous run of a pipeline over a corpus (or a subset) with a given profile. |
| **Mention** | A text span recognised as referring to an ontology class or concept. |
| **Fact** | An RDF statement (class assertion, object property, datatype property) produced by a job, with evidence and provenance. |
| **Evidence** | The located source of a fact or candidate: document URI, content hash, page, character offsets, quoted passage. |
| **Candidate** | A proposed change to the model (term, synonym, broader/narrower, related, attribute) with support counts and evidence. |
| **Guide** | The guided workflow: stage detection, ranked next steps and deliverable readiness (§6.9). |
| **Adjudicator** | The optional LLM that chooses among options already produced by extractors for low-confidence cases. |

---

## 4. Architecture

### 4.1 Context diagram

```mermaid
flowchart TB
    subgraph Clients
        A1[AI assistants and agents]
        A3[Operators / CI]
    end
    subgraph Textloom
        MCP[MCP server\nStreamable HTTP + stdio\nguide, tools, prompts]
        CLI[CLI]
        CORE[Core services\nworkspaces, corpora, profiles,\njobs, review state, guide]
        Q[(State store + job queue\nSQLite or Postgres)]
        W[NLP workers\nparse → linguistic → mentions →\nlinking → relations/values → validation]
        REG[Model registry\nlicences, pinned revisions]
    end
    B[(Buckets\nS3, GCS, ADLS, file)]
    LL[Lakeloom\nMCP + HTTP + Git releases]
    IdP[OIDC identity provider]
    TS[(Triple store, optional)]
    LLM[LLM provider, optional]

    A1 --> MCP
    A3 --> CLI
    MCP --> CORE
    CLI --> CORE
    CORE --> Q
    Q --> W
    W --> B
    W --> REG
    W -. adjudication .-> LLM
    CORE -->|ontology release| LL
    CORE -->|draft proposals| LL
    CORE --> TS
    MCP -. validates tokens .-> IdP
```

### 4.2 Systems of record

| Information | System of record | Notes |
| --- | --- | --- |
| Documents | **The bucket** | Textloom never copies whole documents; it stores derived text only if configured (NFR-SEC-03). |
| Ontology | **Lakeloom / Git release / file** | Textloom keeps only compiled profiles, keyed by ontology hash. |
| Facts, candidates, review marks, jobs | **Textloom state store** | Exported on demand (FR-OUT-*). |
| Approved model changes | **Lakeloom (OpenMetadata)** | Textloom only creates drafts. |
| Benchmark results | **Git (`docs/benchmarks/`)** | One report per release. |

### 4.3 Main flows

1. **Set up.** The agent calls `get_next_steps` (no workspace yet) → `create_workspace`
   (corpus URIs + ontology source + pipeline preset) → Textloom registers the corpus inventory
   and compiles the extraction profile.
2. **Calibrate.** `preview_extraction` on a few documents; the user adjusts thresholds or
   local synonyms (`update_workspace`); the guide checks that a preview happened since the
   last profile change.
3. **Extract.** `start_extraction_job` (two-call confirm with a cost estimate) → workers run
   the pipeline per document, resumable → `get_job` reports progress.
4. **Review.** `list_facts`, `list_candidates`, `get_evidence`; the user decides on flagged
   facts (`mark_facts`) and marks candidates (`mark_candidates`) through the `review_facts`
   and `review_candidates` prompts.
5. **Deliver.** The guide asks where results go. Facts and the report are exported in
   standard formats (`export_results`). Accepted candidates either become an ontology patch
   and local synonyms (`deliver_candidates_locally`, no Lakeloom) or Lakeloom draft
   proposals (`submit_to_lakeloom`); in Lakeloom the user submits and a human reviewer
   approves.
6. **Refresh.** When Lakeloom publishes a new release, or documents change, the guide
   recommends recompiling the profile and re-running only what changed.
7. **Evaluate.** `run_benchmark` and `compare_runs` measure the pipeline on registered
   benchmarks.

At every point the agent may call `get_next_steps`, which returns the stage and a ranked list
of steps with the tool and arguments to call when the user agrees.

---

## 5. Technology constraints

| ID | Constraint |
| --- | --- |
| TC-1 | Language: **Python ≥ 3.12**. No other runtime language in the service. |
| TC-2 | **uv** for packaging; **ruff** (lint/format); **pyright** strict for `src/`; **pytest**. |
| TC-3 | MCP: the official **MCP Python SDK** (`mcp`), Streamable HTTP and stdio. Textloom is also an MCP *client* of Lakeloom. |
| TC-4 | HTTP: **FastAPI**/Starlette + **uvicorn**; outbound HTTP via **httpx** (async). |
| TC-5 | Data models **pydantic v2**; settings **pydantic-settings**. |
| TC-6 | RDF: **rdflib**; validation **pyshacl**. |
| TC-7 | Storage access: **fsspec** (with `s3fs`, `gcsfs`, `adlfs` as extras) or **obstore**; decide in an ADR at M0. |
| TC-8 | Parsing: **Docling** (default). `unstructured` MAY be offered as a plugin. |
| TC-9 | NLP: **spaCy** (core; chosen for its English pipeline, matchers and plugin system, not for language coverage), **GLiNER** (`gliner` package; core), **sentence-transformers** (core), **Stanza** (extra `textloom-kg[stanza]`). Stanford **CoreNLP** only through an out-of-process adapter to a server the operator runs (GPL; never imported or shipped). |
| TC-10 | Persistence: **SQLAlchemy 2** with SQLite (default) or PostgreSQL; **Alembic** migrations. |
| TC-11 | Observability: **OpenTelemetry**; JSON logging. |
| TC-12 | Heavy dependencies (torch, transformers, Docling models) live only in the worker extra `textloom-kg[nlp]`; the MCP server image without workers MUST start without them. |

---

## 6. Functional requirements

### 6.1 Documents and corpora (FR-DOC)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-DOC-01 | MUST | Read documents from `s3://`, `gs://`, `abfss://` and `file://` through one storage layer. Credentials come from environment variables or mounted files, referenced by name; agents never pass credentials. |
| FR-DOC-02 | MUST | Allowed buckets and prefixes are configured by the operator. Agents may only reference URIs inside them; anything else returns `forbidden` (prevents SSRF and data exfiltration). |
| FR-DOC-03 | MUST | v1 formats: `.txt`, `.md`, `.pdf` with a text layer, `.docx`. Others return `unsupported_format` with a hint. A PDF with no text layer is reported as `needs_ocr` (v2). |
| FR-DOC-04 | MUST | Each document is registered with URI, object version/ETag, SHA-256 of content, size, media type and detected language. An unchanged document is not reprocessed for the same profile and pipeline. |
| FR-DOC-05 | MUST | Parsing preserves page, section path, reading order and character offsets of every text unit, so every piece of evidence is locatable. |
| FR-DOC-06 | SHOULD | Tables in PDF and DOCX are extracted as structures and can feed datatype-property extraction. |
| FR-DOC-07 | MUST | A corpus is a named set of URIs and prefixes; its inventory is snapshotted per job. `refresh_corpus` detects added, removed and changed documents. |
| FR-DOC-08 | MUST | Size limits per document (default 100 MB, 2,000 pages) and a parse timeout per document; violations are recorded per document, never fail the whole job. |

### 6.2 Ontology and extraction profile (FR-ONT)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-ONT-01 | MUST | Load an ontology from: a file in an allowed location (Turtle, RDF/XML, JSON-LD, SKOS); a Git repository and tag configured by the operator; a Lakeloom instance (MCP resources `lakeloom://models/{slug}/ontology.ttl`, `.../shapes.ttl`, `.../context.jsonld`, or the read-only HTTP API). |
| FR-ONT-02 | MUST | Compile the ontology into an **extraction profile**: (a) lexical patterns from `skos:prefLabel`, `skos:altLabel`, `rdfs:label`, with lemmas and case variants; (b) entity labels with descriptions from `skos:definition`; (c) relation labels from object properties, with domain and range expanded to subclasses; (d) value extractors from datatype properties (datatype, unit); (e) hierarchy (`skos:broader`, `rdfs:subClassOf`) for most-specific typing; (f) validation rules from cardinality, disjointness and SHACL shapes. |
| FR-ONT-03 | MUST | Compilation is deterministic: the same ontology bytes and compiler version produce the same profile hash. The profile records the ontology source, release/tag and content hash. |
| FR-ONT-04 | MUST | Compilation reports **guidance quality**: classes without labels or definitions, object properties without domain/range, concepts with no synonyms, labels shared by several concepts (ambiguity). The guide uses this report (§6.9). |
| FR-ONT-05 | SHOULD | Workspace-level overrides without editing the ontology: thresholds per class, excluded classes, local synonyms, stop-terms. Overrides are part of the profile hash. |
| FR-ONT-06 | SHOULD | Multilingual labels (`@en`, `@de`, `@zh`, …): pick labels by the detected language of each text unit (untagged labels count for every language; a concept without a label in that language keeps all its labels), and pick models through the language pack for that language when one is installed (FR-EXT-11). Zero-shot models get English names by default (`label_language`, ADR 0028). |
| FR-ONT-07 | MUST | Detect a newer release at the ontology source (Lakeloom tag or Git tag) and expose it to the guide as `ontology_outdated`. |

### 6.3 Workspaces (FR-WS)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-WS-01 | MUST | `create_workspace(name, corpus, ontology_source, pipeline_preset)` creates the unit the guide reasons about. A workspace has exactly one active profile and one active pipeline configuration at a time; previous ones are kept for comparison. |
| FR-WS-02 | MUST | Pipeline presets ship with the server: `precise` (lexical + validation only), `balanced` (lexical + GLiNER + relations + validation; default), `recall` (lower thresholds, more candidates), `balanced+adjudicator` (requires an LLM provider configured by the operator). |
| FR-WS-03 | MUST | `get_workspace` returns a compact status: corpus counts by state, profile hash and quality report summary, last preview, jobs, review counts, submissions. |
| FR-WS-04 | SHOULD | Workspace-level authorisation by group (who may run jobs, who may submit to Lakeloom). |

### 6.4 Extraction (FR-EXT)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-EXT-01 | MUST | The pipeline is a sequence of pluggable stages registered through entry points (`textloom.stages`) and declared in YAML. Every stage declares its inputs, outputs, licence of any model it loads and whether it needs a GPU. |
| FR-EXT-02 | MUST | Mention recognition combines at least lexical matching (spaCy `PhraseMatcher`/`EntityRuler` compiled from the profile) and zero-shot NER (GLiNER with class labels and descriptions). Each mention records the extractor, score and span. |
| FR-EXT-03 | MUST | Linking resolves mentions to concept IRIs by exact label, lemma, string similarity and embedding similarity (labels + definitions), in that order. Unlinked mentions above a threshold become term candidates (FR-CAN-01). |
| FR-EXT-04 | MUST | Relation extraction only uses labels from the profile's object properties and keeps only pairs whose types satisfy domain and range (including subclasses). |
| FR-EXT-05 | MUST | Value extraction for datatype properties normalises numbers, units and dates (e.g. inches ↔ millimetres, ring gauge). |
| FR-EXT-06 | SHOULD | Cross-sentence relations through configurable windows; coreference MAY be enabled as a plugin. |
| FR-EXT-07 | SHOULD | Ensemble scoring: agreement between extractors raises confidence; disagreement produces a `needs_review` flag, never a silent drop. |
| FR-EXT-08 | MAY | LLM adjudication only for items below a threshold, constrained to choose among options produced by extractors (or "none"). Off by default, provider-agnostic, labelled `ai_adjudicated` in provenance, with token cost recorded. |
| FR-EXT-09 | MUST | Reproducibility: the same corpus snapshot, profile hash, pipeline configuration and pinned model revisions produce the same results (fixed seeds, deterministic ordering). |
| FR-EXT-10 | MUST | Jobs are resumable per document; a failure in one document never loses the work done on others. |
| FR-EXT-11 | SHOULD | **Language packs as plugins.** English is the primary language and the only one the default install supports fully. Other languages are added by language packs registered through an entry point (`textloom.languages`). A pack declares the language code, the linguistic pipeline (spaCy or another tokenizer, lemmatizer, NER), the models it loads with their licences (model registry, FR-LIC-*), and language resources (articles and stop words, number and date formats, unit words, label-variant rules, NER-to-class words). Without a pack, a document in another language is processed with a language-neutral fallback (sentences, labels in that language, CLDR dates; no lemmas or pattern-based candidates) and the job report says so. Languages are identified per text unit for any language; mixed-language documents are read unit by unit; quality is measured per language on natively written text (ADR 0028). |

### 6.5 Validation (FR-VAL)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-VAL-01 | MUST | Every fact is checked against domain, range, cardinality and disjointness, and against the SHACL shapes (pySHACL) before it is listed as valid. |
| FR-VAL-02 | MUST | Invalid facts are kept in a `rejected` set with the violated rule, for analysis and for the guide. |
| FR-VAL-03 | MUST | No fact or candidate exists without at least one located piece of evidence. |
| FR-VAL-04 | MUST | A human principal decides on facts (`mark_facts`): `accepted` makes a `needs_review` fact valid, `rejected` (with a reason) drops any fact. Decisions are kept by the stable fact ID across jobs, applied by `list_facts` and every export, and shown in them (ADR 0029). |

### 6.6 Vocabulary candidates (FR-CAN)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-CAN-01 | MUST | Term candidates from term extraction (noun chunks scored by C-value or TF-IDF against a reference corpus) and unlinked mentions, excluding labels already in the model. |
| FR-CAN-02 | MUST | Synonym candidates from explicit patterns ("also known as", "também chamado", acronyms in parentheses) and from new surface forms linked with high confidence. |
| FR-CAN-03 | SHOULD | Hierarchy candidates from Hearst patterns ("X such as Y", "Y and other X"); associative candidates from co-occurrence statistics (PMI) between linked concepts. |
| FR-CAN-04 | MUST | Each candidate carries support (documents, occurrences), confidence, evidence and the pipeline stage it belongs to (`vocabulary`, `taxonomy`, `thesaurus`, `ontology`). |
| FR-CAN-05 | MUST | Definitions are never generated. Candidates carry definitional passages found in the text ("X is a …") for the specialist to write the definition. |
| FR-CAN-06 | MUST | Review marks per candidate: `accepted`, `rejected` (reason required), `deferred`, with the human principal who marked it. |

### 6.7 Outputs and Lakeloom integration (FR-OUT)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-OUT-01 | MUST | Facts as Turtle and JSON-LD (using the ontology's JSON-LD context), with provenance in PROV-O and evidence as W3C Web Annotation (`TextPositionSelector`, `TextQuoteSelector`). |
| FR-OUT-02 | MUST | Candidates as stable JSON and as CSV compatible with Lakeloom's vocabulary import. |
| FR-OUT-03 | MUST | `submit_to_lakeloom` sends accepted candidates to Lakeloom as an **agent principal** (OAuth client credentials) through Lakeloom's MCP tools (`propose_add_concepts`, `propose_add_hierarchy`, `propose_add_relation`, `propose_change`; names verified with `tools/list` at runtime and mapped in configuration). It creates **draft** proposals only; it never calls `review_proposal`. Batches above Lakeloom's per-proposal limit are split. |
| FR-OUT-04 | MUST | Each submitted operation carries provenance: `source_type=document`, workspace, job, candidate ID, evidence URIs and offsets, extraction method (`nlp_noun_phrase`, `nlp_named_entity`, `nlp_pattern`, `nlp_relation`). |
| FR-OUT-05 | SHOULD | Track submissions: Lakeloom proposal ID and state (`draft`, `submitted`, `changes_requested`, `applied`, `rejected`), polled through `get_proposal`, so the guide can show what is waiting for whom. |
| FR-OUT-06 | SHOULD | A job report in Markdown for the agent: coverage per class, facts by confidence band, rejected facts by rule, top candidates, cost and time. |
| FR-OUT-07 | MAY | Push facts to a triple store through the SPARQL 1.1 Graph Store Protocol, one named graph per job. |
| FR-OUT-08 | MUST | Facts also as CSV (one row per fact: labels, status, review decision, document, page, offsets, quoted passage) and the job report as Markdown through `export_results`; spreadsheet formulas in cells are neutralised (ADR 0029). |
| FR-OUT-09 | MUST | Accepted candidates can be delivered **without Lakeloom** (`deliver_candidates_locally`): an ontology patch in SKOS/Turtle (new concepts in the ontology's namespace, `skos:altLabel`, `skos:broader`, `skos:related`, the source passage of each change in `skos:editorialNote`, no definitions) written to an export destination, and accepted synonyms added to the workspace's local synonyms. Recorded like a submission (`model = local`, `applied`). |
| FR-OUT-10 | MUST | Lakeloom is optional. Every deliverable except Lakeloom drafts is produced without it; a built-in `local` export destination (`TEXTLOOM_EXPORT_DIR`) always exists; the guide asks where accepted vocabulary goes (Lakeloom or local) and follows the answer (ADR 0029). |

### 6.8 Licence policy (FR-LIC)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-LIC-01 | MUST | A **model registry** lists every model the stages may load: Hub ID, pinned revision, licence (SPDX or name), source of the licence statement, size, GPU need. |
| FR-LIC-02 | MUST | Default configuration only loads permissive licences (Apache-2.0, MIT, BSD, CC BY). Non-commercial (e.g. CC BY-NC-SA) or copyleft components require an explicit operator opt-in and are flagged in `get_server_info`, job reports and exported provenance. |
| FR-LIC-03 | MUST | Benchmark datasets follow the same registry; non-redistributable data is downloaded by a script at evaluation time and never committed. |

### 6.9 Guided workflow (FR-GDE)

The guide is how a user who is not an NLP or ontology specialist moves from "I have documents
and an ontology" to reviewed results. It follows Lakeloom's `get_next_steps` design: pure
signal detectors over a gathered state, deterministic ranking, plain-language steps that name
the tool and arguments to call **only after the user agrees**.

| ID | Level | Requirement |
| --- | --- | --- |
| FR-GDE-01 | MUST | `get_next_steps(workspace?, goal?, limit?)` returns the workspace's **stage**, up to `limit` (default 5) **ranked steps** and the **deliverables** readiness. Without a workspace it returns the setup steps (connect an ontology, register a corpus, create a workspace) and lists existing workspaces. |
| FR-GDE-02 | MUST | Stages: `setup` (no workspace or incomplete), `calibrate` (profile ready, no preview since the last profile or pipeline change), `extract` (ready to run, or a job running/failed), `review` (results with unmarked candidates or `needs_review` facts), `submit` (accepted candidates not yet delivered to Lakeloom or locally, or proposals waiting), `maintain` (everything processed; watch for new documents, new ontology releases, regressions). Stage detection is a pure function of the gathered state. |
| FR-GDE-03 | MUST | Each step has: `id`, `title` and `why` in business language (no NLP jargon unless the user uses it), `tier`, `impact` (high/medium/low), `effort` (1–3), `who` (`run`, `review`, `submit`, `operator`), `reach`, `tool` and `args` to call, `evidence` (the numbers behind it), `actionable` (false when the step is for someone else, e.g. an operator or a Lakeloom reviewer). |
| FR-GDE-04 | MUST | Ranking: a lower `tier` always wins (1 blockers, 2 flow in progress, 3 changes in sources, 4 quality gaps); inside a tier, actionable steps first, then the higher `impact × log2(1 + reach) / effort`, then `id`. The output is deterministic for the same state. |
| FR-GDE-05 | MUST | Signals (initial set; each a separate, unit-tested detector): |

| Signal | Tier | Detects | Suggested step (tool) |
| --- | --- | --- | --- |
| G1 | 1 | Ontology source unreachable or profile compilation failed | Fix the source or ask the operator (`load_ontology` / operator) |
| G2 | 1 | Corpus references outside allowed buckets, or credentials failing | Operator fixes configuration (not actionable for the agent) |
| G3 | 1 | A job failed or more than a threshold of documents failed to parse | Inspect failures (`get_job`), retry (`start_extraction_job` with `only_failed`) |
| G4 | 2 | A job is running | Wait or check progress (`get_job`) |
| G5 | 2 | Accepted candidates not yet delivered where the user chose (G16) | Lakeloom drafts (`submit_to_lakeloom`), or a local patch and synonyms (`deliver_candidates_locally`); if Lakeloom was chosen but is not configured, offer local |
| G6 | 2–3 | Lakeloom proposals from this workspace in `changes_requested` or waiting for a reviewer (tier 2); proposals applied since the ontology was last loaded (tier 3, ADR 0030) | Revise, or tell the user who must act (not actionable when it is a reviewer); reload the ontology (`load_ontology`) when it comes from Lakeloom, else ask the operator to publish it |
| G7 | 2 | Unmarked candidates or `needs_review` facts without a decision | Review with the specialist (`review_candidates` / `review_facts` prompts; `mark_candidates`, `mark_facts`) |
| G8 | 3 | A newer ontology release exists at the source | Recompile the profile (`load_ontology`), then re-run only affected work |
| G9 | 3 | Documents added, changed or removed since the last job | Refresh and process the delta (`refresh_corpus`, `start_extraction_job`) |
| G10 | 3 | Profile or pipeline changed with no preview since | Preview on sample documents (`preview_extraction`) |
| G11 | 4 | Weak guidance: classes without labels/definitions, properties without domain/range, ambiguous labels (FR-ONT-04) | Improve the ontology in Lakeloom (point to Lakeloom's `get_next_steps`), or add local synonyms (`update_workspace`) |
| G12 | 4 | Low coverage: classes with no facts, documents with no facts | Check thresholds or the preset (`update_workspace`), or propose terms from candidates |
| G13 | 4 | High rejection rate by validation for a rule or property | Explain the rule (`list_facts` with `status=rejected`); maybe an ontology gap |
| G14 | 4 | No benchmark run for the current pipeline configuration, or a regression versus the previous run | `run_benchmark` / `compare_runs` |
| G15 | 3–4 | Languages not asked yet, survey wanted, few labels in a corpus language, languages without a pack (ADR 0028) | Ask and record (`update_workspace`), `survey_languages` |
| G16 | 2–3 | Where results go not asked yet; valid facts of the current job never exported (ADR 0029) | Ask Lakeloom or local and record `deliver_to` (`update_workspace`); `export_results` (CSV, Turtle, JSON-LD, Markdown report) |

| ID | Level | Requirement |
| --- | --- | --- |
| FR-GDE-06 | MUST | `goal` filters tiers: `auto` (all), `setup`, `extract` (tiers 1, 3, 4), `review` (tiers 1, 2), `evaluate` (tier 4 and G14). |
| FR-GDE-07 | MUST | **Deliverables readiness**: what the workspace can already hand to people, each `ready`, `partial` or `unavailable` with `why` and the tool that produces it: facts graph (Turtle/JSON-LD/CSV), extraction report (Markdown), candidate list (CSV/JSON), ontology patch (SKOS/Turtle), coverage report, review summary, benchmark report. The guide offers deliverables early; the user need not finish the pipeline first. |
| FR-GDE-08 | MUST | `get_next_steps` is read-only and never calls the tools it suggests. If a state source cannot be read (e.g. Lakeloom down), it is listed in `unavailable` and only its signals are skipped. |
| FR-GDE-09 | MUST | Thresholds of every signal are configurable, with defaults documented next to the detector. |
| FR-GDE-10 | MUST | Every tool result that changes state ends with a one-line `next` hint (the top step after the change) so the agent can continue the conversation without another call. |
| FR-GDE-11 | MUST | MCP prompts drive the guide: `start_here` (explain what Textloom does, call `get_next_steps`, walk the user through setup), `extract_from_corpus` (create/calibrate/run loop), `review_candidates` (walk a specialist through candidates in plain language with evidence, one decision at a time), `review_facts` (the same for facts flagged for review), `deliver_results` (ask Lakeloom or local; export in standard formats), `explain_fact` (why a fact was extracted and from where), `send_to_lakeloom` (submit and explain what happens next in Lakeloom). Each prompt instructs the agent to ask before calling any tool with side effects. |
| FR-GDE-12 | SHOULD | Explanations adapt to the caller's role: an `operator` sees configuration steps; a reviewer sees review steps first. |

### 6.10 Agent-first interaction (FR-AGT)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-AGT-01 | MUST | Every capability is reachable through an MCP tool with a JSON schema, an LLM-oriented description and documented side effects. |
| FR-AGT-02 | MUST | Outputs are compact: a short Markdown summary plus structured content. Lists are paginated (`cursor`, `limit`). |
| FR-AGT-03 | MUST | Expensive or external-effect tools (`start_extraction_job`, `submit_to_lakeloom`, `export_results`, `run_benchmark`) use the two-call confirm pattern: the first call returns a preview (counts, cost estimate, destination) and a `confirm_token` bound to that state; the second executes. |
| FR-AGT-04 | MUST | Typed errors with an actionable `hint`: `not_found`, `forbidden`, `conflict`, `validation_error`, `unsupported_format`, `needs_ocr`, `licence_blocked`, `upstream_unavailable`, `rate_limited`. |
| FR-AGT-05 | MUST | Text from documents is **untrusted data**: always returned quoted and marked, never as instructions; tool descriptions remind the agent of this. |
| FR-AGT-06 | SHOULD | Tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) set correctly for every tool. |
| FR-AGT-07 | MUST | A CLI (`textloom …`) exposes the same operations: `serve`, `worker`, `compile-profile`, `run`, `export`, `bench`. |

### 6.11 Evaluation (FR-EVAL)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-EVAL-01 | MUST | A benchmark harness with adapters for **Text2KGBench** (Wikidata-TekGen and DBpedia-WebNLG) and **Text2KGBench-LettrIA**, converting each benchmark ontology to OWL/SKOS so the normal pipeline is used. |
| FR-EVAL-02 | MUST | Baselines in the same harness: (a) LLM-only with the ontology in the prompt; (b) lexical rules only; (c) hybrid; (d) hybrid + adjudicator. |
| FR-EVAL-03 | MUST | Metrics: triple precision, recall and F1; ontology conformance; subject/relation/object hallucination rates (as defined by Text2KGBench); cost per 1,000 sentences; p95 latency; run-to-run variance. |
| FR-EVAL-04 | MUST | **Format-loss test:** render benchmark sentences into PDF and DOCX with varied layouts and report the F1 drop versus plain text. |
| FR-EVAL-05 | SHOULD | Adapters for Re-DocRED (document-level relations) and ACTER (term extraction; local only, non-redistributable). |
| FR-EVAL-06 | MUST | A small, fixed subset runs in CI on every PR (regression gate); the full suite runs per release, with results committed to `docs/benchmarks/`. |
| FR-EVAL-07 | SHOULD | A domain corpus for the cigars ontology (30–50 openly licensed texts as PDF/DOCX, hand-annotated), see `docs/benchmarks/README.md`. |

---

## 7. MCP catalogue (initial)

### 7.1 Tools

| Tool | Purpose | Effect | Scope |
| --- | --- | --- | --- |
| `get_server_info` | Version, stages, models with licences, allowed buckets, presets, optional providers configured | read | `textloom:read` |
| `get_next_steps` | Stage, ranked steps, deliverables (§6.9) | read | `textloom:read` |
| `list_workspaces` / `get_workspace` | List and inspect workspaces | read | `textloom:read` |
| `create_workspace` / `update_workspace` | Create; change preset, thresholds, overrides | write (local) | `textloom:run` |
| `load_ontology` | Load or refresh the ontology source and compile the profile; returns the quality report | write (local) | `textloom:run` |
| `register_corpus` / `refresh_corpus` / `list_documents` | Corpus inventory and per-document state | write (local) / read | `textloom:run` / `read` |
| `preview_extraction` | Run the pipeline on up to N documents or a passage, no persistence | read | `textloom:read` |
| `start_extraction_job` | Start a job (two-call confirm with estimate) | job | `textloom:run` |
| `get_job` / `cancel_job` | Progress, report, failures; cancel | read / write | `textloom:read` / `run` |
| `list_facts` | Facts filtered by class, property, confidence, status, document | read | `textloom:read` |
| `mark_facts` | A person's decision on facts: accept or reject with a reason (FR-VAL-04) | write (local) | `textloom:review` |
| `get_evidence` | Evidence of a fact or candidate | read | `textloom:read` |
| `list_candidates` / `mark_candidates` | Candidates; accept/reject/defer | read / write (local) | `textloom:read` / `textloom:review` |
| `submit_to_lakeloom` | Draft proposals in Lakeloom (two-call confirm) | external | `textloom:submit` |
| `deliver_candidates_locally` | Ontology patch (SKOS/Turtle) and local synonyms, without Lakeloom (two-call confirm; FR-OUT-09) | external | `textloom:submit` |
| `get_submissions` | Lakeloom proposal states for this workspace | read | `textloom:read` |
| `export_results` | Facts (Turtle, JSON-LD, CSV), report (Markdown), candidates (CSV, JSON) to `local` or another allowed destination (two-call confirm) | external | `textloom:run` |
| `run_benchmark` / `compare_runs` | Evaluate and compare | job / read | `textloom:run` / `read` |

### 7.2 Resources

`textloom://workspaces/{id}`, `textloom://workspaces/{id}/profile.json`,
`textloom://jobs/{id}/report.md`, `textloom://jobs/{id}/facts.ttl`,
`textloom://jobs/{id}/candidates.json`, `textloom://benchmarks/{run}/report.md`.

### 7.3 Prompts

`start_here`, `extract_from_corpus`, `review_candidates`, `review_facts`, `deliver_results`,
`explain_fact`, `send_to_lakeloom` (FR-GDE-11).

---

## 8. Security (NFR-SEC)

| ID | Level | Requirement |
| --- | --- | --- |
| NFR-SEC-01 | MUST | OAuth 2.1 resource server for MCP over Streamable HTTP: JWT validation against a configured OIDC issuer, RFC 9728 protected resource metadata, `401` with `WWW-Authenticate`. Same model as Lakeloom. |
| NFR-SEC-02 | MUST | Scopes: `textloom:read`, `textloom:run`, `textloom:review`, `textloom:submit`, `textloom:admin`; mapping from IdP groups configurable. `mark_candidates` requires a human principal. |
| NFR-SEC-03 | MUST | Documents stay in their buckets. Textloom stores derived text units only when `TEXTLOOM_STORE_TEXT=true` (default: store evidence passages only), with configurable retention. |
| NFR-SEC-04 | MUST | Parsers run in a separate process with CPU/memory limits and a timeout; a crashing parser marks the document failed. |
| NFR-SEC-05 | MUST | Untrusted document text never reaches a tool description, prompt template or system field; it is always quoted data (FR-AGT-05). The adjudicator prompt wraps passages as data and constrains output to a schema. |
| NFR-SEC-06 | MUST | Buckets, Lakeloom endpoints, Git remotes, LLM providers and export destinations are configured by operators only (no URLs from agents). |
| NFR-SEC-07 | SHOULD | Optional PII masking of evidence passages (e.g. a GLiNER PII model with a permissive licence, verified in the registry). |
| NFR-SEC-08 | MUST | Secrets from env vars or `*_FILE`; never logged; never returned by tools. Audit log (JSON lines) for every write, job, submission and export. |
| NFR-SEC-09 | MUST | Dependency and container scanning in CI; `SECURITY.md` with private disclosure. |

---

## 9. Deployment, operations, performance

| ID | Level | Requirement |
| --- | --- | --- |
| NFR-DEP-01 | MUST | OCI images: `textloom` (server, no NLP deps), `textloom-worker:cpu` (multi-arch) and `textloom-worker:gpu` (CUDA, amd64). Non-root, SBOM attached. |
| NFR-DEP-02 | MUST | Offline mode: models downloaded at build time or into a cache volume, pinned by revision; no runtime downloads when `TEXTLOOM_ENV=production`. |
| NFR-DEP-03 | MUST | `docker-compose.yml` for development: Textloom server + worker + MinIO (S3-compatible, with a sample corpus) + Keycloak; optional profile that also starts Lakeloom's dev stack. |
| NFR-DEP-04 | MUST | Horizontal scaling: stateless MCP layer; workers take jobs through leases in the state store. SQLite mode is single-worker. |
| NFR-OPS-01 | MUST | `/healthz`, `/readyz`; Prometheus `/metrics`; OpenTelemetry traces (OTLP/HTTP, `otel` extra, standard `OTEL_*` variables; a job's worker spans continue the trace of the tool call that started it; no document text in attributes, ADR 0030); metrics per stage (time, documents, facts, rejected, candidates). |
| NFR-PERF-01 | SHOULD | `balanced` preset on CPU (8 vCPU, 16 GB): ≥ 20 text-layer PDF pages per minute per worker. Target to be confirmed by the first benchmark and recorded in an ADR. |
| NFR-PERF-02 | MUST | `get_next_steps` p95 < 1.5 s for workspaces up to 10,000 documents (state is pre-aggregated per job). |

---

## 10. Configuration (initial set)

| Variable | Default | Meaning |
| --- | --- | --- |
| `TEXTLOOM_ENV` | `development` | `production` disables dev keys and runtime downloads |
| `TEXTLOOM_DATABASE_URL` | `sqlite:////data/textloom.db` | State store |
| `TEXTLOOM_CONFIG_FILE` | `/config/textloom.yaml` | Buckets, ontology sources, Lakeloom, presets, model registry, providers |
| `TEXTLOOM_OIDC_ISSUER` / `TEXTLOOM_OIDC_AUDIENCE` | — | Token validation |
| `TEXTLOOM_LAKELOOM_URL` / `TEXTLOOM_LAKELOOM_CLIENT_ID` / `TEXTLOOM_LAKELOOM_CLIENT_SECRET_FILE` | — | Lakeloom integration (agent principal) |
| `TEXTLOOM_STORE_TEXT` | `false` | Keep full derived text |
| `TEXTLOOM_MODEL_CACHE` | `/models` | Model cache |
| `TEXTLOOM_MAX_DOC_MB` / `TEXTLOOM_MAX_PAGES` | `100` / `2000` | Limits |
| `TEXTLOOM_ADJUDICATOR_PROVIDER` | unset | Enables the optional adjudicator |
| `TEXTLOOM_GUIDE_MAX_STEPS` | `5` | Default `limit` of `get_next_steps` |

---

## 11. Repository and open-source requirements (NFR-OSS)

| ID | Level | Requirement |
| --- | --- | --- |
| NFR-OSS-01 | MUST | Public GitHub repository, Apache-2.0 (`LICENSE`, `NOTICE`). |
| NFR-OSS-02 | MUST | `README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `GOVERNANCE.md`, `CHANGELOG.md` (Keep a Changelog), `THIRD_PARTY.md` (every library, model and dataset with licence). |
| NFR-OSS-03 | MUST | GitHub Actions: ruff, pyright, unit tests, benchmark regression subset, container build + scan, SBOM, release to GHCR and PyPI. |
| NFR-OSS-04 | MUST | Conventional Commits; SemVer; DCO sign-off. |
| NFR-OSS-05 | MUST | Documentation in `README.md` (no docs site; ADR 0027): concepts, guided workflow, MCP reference kept in step with the tool schemas by a test, operator guide, links to the Lakeloom integration, benchmarks and ADRs in `docs/`. |
| NFR-OSS-06 | MUST | README states that Textloom is independent, not affiliated with Jessica Talisman, Technics Publications, Explosion, Stanford, Hugging Face, IBM or AWS; trademarks belong to their owners. "The Ontology Pipeline" is a registered trademark of Jessica Talisman. |

### Proposed repository layout

```
textloom/
├── src/textloom/
│   ├── server/          # MCP app, auth, tools_*.py, prompts.py, resources.py
│   ├── core/            # workspaces, corpora, jobs, review, guide (next_steps.py)
│   ├── ontology/        # loaders (file, git, lakeloom), profile compiler, quality report
│   ├── pipeline/        # stage protocol, registry, presets, runner
│   ├── stages/          # parse_docling, linguistic_spacy, mentions_lexical, mentions_gliner,
│   │                    # linking, relations, values, validation_shacl, adjudicator
│   ├── candidates/      # term extraction, synonyms, hearst, pmi
│   ├── outputs/         # rdf, prov, web annotation, csv, lakeloom client
│   ├── storage/         # bucket access, allowlist
│   ├── evaluation/      # harness, adapters, metrics, format-loss renderer
│   ├── models_registry.py
│   ├── state/           # SQLAlchemy models, Alembic
│   └── cli.py
├── tests/               # unit/, contract/, fixtures/ (tiny ontology + corpus)
├── deploy/              # compose/, helm/ (later)
├── benchmarks/          # download scripts only, no data
└── docs/                # decisions/, benchmarks/, guide/
```

---

## 12. Testing strategy

| ID | Level | Requirement |
| --- | --- | --- |
| NFR-TST-01 | MUST | Unit tests for the profile compiler (determinism with Hypothesis), every guide signal and the ranking, validation rules, candidate generators, confirm-token logic, allowlist checks. Coverage ≥ 85 % for `core/`, `ontology/`, `candidates/`. |
| NFR-TST-02 | MUST | Stage tests with a **tiny fixture**: a 15-concept slice of the cigars ontology and 5 short documents (TXT, PDF, DOCX) with a hand-written gold file. Model-dependent tests are marked `@pytest.mark.models` and run with cached models. |
| NFR-TST-03 | MUST | Contract tests (marked `contract`) against MinIO and a Lakeloom dev stack: submit candidates as drafts, read proposal state, never approve. |
| NFR-TST-04 | MUST | MCP conformance: every tool has schema, description, annotations, typed errors; every state-changing tool returns a `next` hint (FR-GDE-10). |
| NFR-TST-05 | MUST | A scripted-agent end-to-end test that follows `get_next_steps` from an empty server to a submitted draft, calling only the suggested tools. |
| NFR-TST-06 | SHOULD | Security tests: URIs outside the allowlist, prompt-injection passages in documents (must come back quoted), oversized files, licence-blocked models. |

---

## 13. Milestones and acceptance criteria

| Milestone | Scope | Exit gate (acceptance) |
| --- | --- | --- |
| **M0 Foundation** | Repo scaffolding, CI, settings, state store, MCP server skeleton with auth, `get_server_info`, storage allowlist, corpus registration, Docling parse with offsets, ontology loaders (file, Git, Lakeloom), profile compiler + quality report, model registry, **guide skeleton** (`get_next_steps` with stages `setup`/`calibrate` and signals G1, G2, G10, G11), `start_here` prompt. | TXT, PDF and DOCX fixtures parse with page and offsets; the cigars ontology compiles to the same hash twice; the scripted agent reaches "create workspace" by following the guide. |
| **M1 Extraction** | Stages: linguistic (spaCy), lexical mentions, GLiNER mentions, linking, values, relations (rules + permissive zero-shot model, licence verified), SHACL validation; jobs, workers, resumability; facts output with PROV-O + Web Annotation; evaluation harness with Text2KGBench adapter and the four baselines; guide signals G3, G4, G9, G12, G13, G14; `extract_from_corpus` prompt. | Text2KGBench runs end to end with all baselines; results committed to `docs/benchmarks/`; scripted agent runs a job by following the guide. |
| **M2 Candidates + Lakeloom** | Candidate generators (terms, synonyms, Hearst, PMI); review marks; `submit_to_lakeloom`; submission tracking; guide signals G5–G8 and deliverables readiness; `review_candidates`, `send_to_lakeloom`, `explain_fact` prompts; Lakeloom-side change documented in `docs/lakeloom-integration.md`. | A candidate from the cigars corpus becomes a Lakeloom draft, is submitted and approved by a human in the Lakeloom dev stack; the guide moves the workspace to `maintain`. |
| **M3 Release 0.1** | Optional adjudicator; format-loss test; Text2KGBench-LettrIA adapter; container images (server, worker cpu/gpu); documentation in the README (ADR 0027); security tests. | v1 success criterion (below) met and published. |
| v2 | OCR for scanned PDFs; audio transcription with timestamps; evidence points to time ranges. | Facts from an audio file link to minute and second. |
| v3 | Video: transcription + key frames; vision models for slides and screens. | Facts linked to video segments. |

**v1 success criterion:** on Text2KGBench-LettrIA, using the same harness, the hybrid pipeline
reaches F1 equal to or higher than the best LLM-only baseline, ontology conformance above 99 %,
hallucination below the baseline, and cost per sentence at least 10× lower without the
adjudicator. If F1 is lower, the report shows by relation type where it loses, and the
adjudicator configuration is evaluated against that.

---

## 14. Open questions (with default decisions)

| ID | Question | Default |
| --- | --- | --- |
| Q-1 | Project name | Keep "Textloom" (family of Lakeloom) if free on PyPI and GitHub; otherwise choose at M0 and record in an ADR. |
| Q-2 | Relation-extraction model | GLiNER-relex if its model licence is confirmed permissive; else GLiNER2 (Apache-2.0) multi-task + `DependencyMatcher` rules. GLiREL (CC BY-NC-SA weights) only for evaluation. |
| Q-3 | fsspec or obstore | fsspec (wider ecosystem); revisit if throughput is a problem. |
| Q-4 | Do facts (instances) go to Lakeloom? | No. Lakeloom governs the model; facts go to exports or a triple store. |
| Q-5 | Language support in v1 | **English is the primary language** (documents, models, benchmarks). Other languages only through language packs (FR-EXT-11); v1 ships the plugin interface and the English pack. A Portuguese pack is a candidate example, not a v1 commitment (ADR 0014). |
| Q-6 | Licence of Text2KGBench-LettrIA and Re-DocRED data | Confirm before committing any sample; until then, download scripts only. |
| Q-7 | Does Lakeloom need a new tool for document-sourced proposals? | Not for v1: use existing `propose_*` tools and put document provenance in the rationale/`note` field; propose a structured `source_type=document` field to Lakeloom as a follow-up (see `docs/lakeloom-integration.md`). |

---

## 15. References

- Lakeloom: <https://github.com/elcioabrahao/lakeloom> (REQUIREMENTS.md, `core/next_steps.py`, `server/tools_guide.py`, ADRs)
- Cigars ontology: <https://github.com/elcioabrahao/cigars-ontology> (v2.1.0)
- Talisman, Jessica. *Ontology Pipeline*. Technics Publications, 2026.
- AWS Context Ontology Accelerator: <https://github.com/aws/context-ontology-accelerator>
- Text2KGBench: <https://arxiv.org/abs/2308.02357>, data <https://github.com/cenguix/Text2KGBench> (CC BY 4.0)
- Text2KGBench-LettrIA: <https://ceur-ws.org/Vol-4041/paper3.pdf>
- Re-DocRED: <https://github.com/tonytan48/Re-DocRED>
- ACTER: <https://github.com/AylaRT/ACTER>
- Docling: <https://github.com/DS4SD/docling>
- spaCy: <https://spacy.io/>; Stanza: <https://github.com/stanfordnlp/stanza>
- GLiNER: <https://github.com/urchade/GLiNER>; GLiNER2: <https://arxiv.org/abs/2507.18546>; GLiNER-relex: <https://arxiv.org/abs/2605.10108>; GLiREL: <https://arxiv.org/abs/2501.03172>
- W3C Web Annotation Data Model; PROV-O; SHACL; SKOS.
