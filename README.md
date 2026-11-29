# Textloom

**Read your documents through your ontology: extract facts and vocabulary from PDFs, Word
files and text in your buckets, guided by the semantic model you already curate, by talking
to an AI assistant.**

> **Status: M0 (foundation) done.** Parsing with offsets, ontology loading and compilation,
> corpora, the guide (`get_next_steps`) and the MCP server work; extraction stages arrive in
> M1 (see [REQUIREMENTS.md](REQUIREMENTS.md#13-milestones-and-acceptance-criteria) and
> [docs/backlog](docs/backlog/)). "Textloom" is a working name.

## Quick start (M0)

```bash
uv sync --extra nlp                       # Docling is needed for PDF and DOCX
cp deploy/textloom.example.yaml textloom.yaml   # edit buckets and ontology sources
TEXTLOOM_CONFIG_FILE=textloom.yaml TEXTLOOM_DATABASE_URL=sqlite:///textloom.db \
  uv run textloom serve                   # MCP over stdio; add it to your assistant
```

Then ask the assistant to use the `start_here` prompt, or *"what should I do next?"*.
Operators: see [docs/operator-guide.md](docs/operator-guide.md).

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
  choosing only among options the extractors found.
- **Humans decide.** New terms, synonyms and relations become draft proposals in
  [Lakeloom](https://github.com/elcioabrahao/lakeloom), where only a human reviewer can
  approve them.
- **A guide at every step.** Ask the assistant *"what should I do next?"*: Textloom tells you
  where you are (setup, calibrate, extract, review, submit, maintain) and the next steps, in
  plain language.
- **Measured, not claimed.** Quality is reported on open benchmarks (Text2KGBench and its
  LettrIA revision) against LLM-only extraction on the same harness.

## How it works

```mermaid
flowchart LR
    U([You]) <--> A[AI assistant]
    A <-->|MCP| T[Textloom]
    T -->|reads| B[(Buckets\nPDF, DOCX, TXT)]
    L[Lakeloom] -->|ontology release| T
    T -->|draft proposals| L
    R([Reviewer]) -->|approves| L
    T -->|facts + evidence| G[(RDF export /\ntriple store)]
```

1. The assistant calls `get_next_steps`; Textloom explains what is missing.
2. You point it at documents in a bucket and at an ontology (a file, a Git release or a
   Lakeloom model). Textloom compiles the extraction profile and reports how well the
   ontology can guide extraction.
3. You preview on a few documents, adjust, then run a job.
4. You review facts and candidates with their evidence; accepted candidates go to Lakeloom
   as drafts; a reviewer approves them there.
5. When documents or the ontology change, the guide tells you what to re-run.

## Documentation

| If you want to… | Read |
|-----------------|------|
| Know exactly what will be built | [REQUIREMENTS.md](REQUIREMENTS.md) |
| Work on the code with Claude Code | [CLAUDE.md](CLAUDE.md) |
| Understand why it is a separate project | [ADR 0002](docs/decisions/0002-separate-project-from-lakeloom.md) |
| See the licence rules for models and data | [ADR 0003](docs/decisions/0003-model-and-data-licence-policy.md) |
| See how the step-by-step guide works | [ADR 0004](docs/decisions/0004-guided-workflow.md) |
| Connect it to Lakeloom | [docs/lakeloom-integration.md](docs/lakeloom-integration.md) |
| See how quality is measured | [docs/benchmarks/README.md](docs/benchmarks/README.md) |
| Configure and run a server | [docs/operator-guide.md](docs/operator-guide.md) |

## Credits and license

Textloom is licensed under the Apache License 2.0.

The staged method follows Jessica Talisman, *Ontology Pipeline* (Technics Publications, 2026).
*The Ontology Pipeline®* is her registered trademark.

Textloom is an **independent project**. It is not affiliated with, endorsed by, or sponsored
by Jessica Talisman, Technics Publications, Explosion (spaCy), Stanford University, Hugging
Face, IBM (Docling), Amazon Web Services or the authors of the benchmarks it uses. All
trademarks belong to their respective owners.
