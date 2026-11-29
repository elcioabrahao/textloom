# 0002. A separate project, integrated with Lakeloom

- Status: accepted
- Date: 2026-11-29
- Requirements: G-2, FR-ONT-01, FR-OUT-03, FR-OUT-04, NFR-DEP-01

## Context

Document-based knowledge extraction could be added to Lakeloom (an `lakeloom[nlp]` extra was
an open question in Lakeloom's `docs/guides/ontology-workflow-plan.md`) or built as a new
project.

Lakeloom's requirements declare as non-goals: embedding an LLM, moving or copying lake data,
and handling anything beyond metadata and aggregate profiles. Its services are lightweight
(FastAPI, rdflib, OpenMetadata client) with read tools under 1.5 s p95. Extraction needs
document content, PyTorch, transformer models of hundreds of MB, batch workers and optional
GPUs, and its models and benchmarks change much faster than ontology governance.

## Decision

Build Textloom as a separate repository and service, Apache-2.0, with the same stack and
conventions as Lakeloom. Integrate through public contracts only:

- **In:** Textloom reads ontology releases from Lakeloom's MCP resources
  (`lakeloom://models/{slug}/...`), its read-only HTTP API or Git tags. It never talks to
  OpenMetadata directly.
- **Out:** Textloom acts as an agent principal and calls Lakeloom's existing `propose_*`
  tools to create draft proposals with document provenance. It never approves.
- Users get one journey through their assistant, which connects both MCP servers; Textloom's
  `send_to_lakeloom` prompt and guide explain the hand-over.

## Consequences

- Lakeloom stays small and stable; Textloom can iterate on models and evaluation.
- Textloom also works without Lakeloom (ontology from a file or Git), e.g. with the published
  cigars ontology.
- A small, optional Lakeloom follow-up is proposed: a structured provenance field
  (`source_type=document`) on proposals (see `docs/lakeloom-integration.md`).
- Two servers to deploy for the full flow; the dev compose file offers a profile that starts
  both.
