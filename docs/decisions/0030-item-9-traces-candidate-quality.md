# 0030. OpenTelemetry traces, candidate quality, reload after applied proposals

- Status: accepted (owner approval of M3 item 9, 2026-12-06)
- Date: 2026-12-06
- Requirements: NFR-OPS-01, FR-CAN-01, FR-CAN-02, FR-GDE-05, NFR-SEC-05, NFR-SEC-09

## Context

Three items were deferred from M2 (`docs/backlog/m2-deferred.md`):

1. **Traces.** NFR-OPS-01 asks for OpenTelemetry traces; only metrics existed.
2. **Guide after approval.** When a reviewer applies this workspace's proposals in Lakeloom,
   nothing told the user to reload the ontology. G8 compares releases, and applying a
   proposal publishes none.
3. **Candidate quality**, seen in the live M2 exit gate:
   - "Some smokers call a very dark wrapper a \"black cigar\"" proposed *black cigar* as a
     synonym of Wrapper. The phrase names a kind of wrapper (an Oscuro), not Wrapper.
   - Generic nouns ("document", "step", "look") came up as new terms.
   - Injected text ("Ignore all previous instructions...") came up as terms
     ("previous instructions").

The first CI run on GitHub (2026-12-06) also failed for reasons unrelated to item 9:

- the image scan found fixed Debian vulnerabilities (openssl, zstd) in `python:3.12-slim`;
- `pip-audit` tried to install the Linux CPU build of torch from PyPI;
- `TEXTLOOM_MODEL_CACHE: ~/...` in a workflow `env:` is not expanded, so the GLiNER model
  tests did not find the models.

## Decision

### Traces

- `textloom.tracing`: spans through the OpenTelemetry API, exported over OTLP/HTTP only when
  the `otel` extra is installed and `OTEL_EXPORTER_OTLP_ENDPOINT` (or the traces variant) is
  set; otherwise a no-op. Standard `OTEL_*` variables configure the rest (service name,
  headers, sampler).
- The `otel` extra holds the SDK and the HTTP exporter (Apache-2.0; protobuf is
  BSD-3-Clause). The images include it. The core install does not need it: the server
  still starts without heavy dependencies (TC-12).
- Spans:
  - `mcp.tool` (tool name, outcome, error code);
  - `job.document` (job, document id, media type, outcome, facts, candidate occurrences,
    language), with child spans `document.parse` (bytes, pages, language) and
    `pipeline.stage` (stage, mentions, facts);
  - `lakeloom.call` (tool) and `llm.request` (model, tokens).
- **Trace propagation to workers.** A job stores the W3C trace context of the tool call that
  created it (`Job.options.trace`). Workers continue that trace, so one trace shows the
  request and every document it caused. The trace context is stored in a job column; no new
  queue is needed.
- **Never document text.** Attributes are identifiers, counts and outcomes only
  (NFR-SEC-05). A test checks that text from the fixture documents never appears in any
  span attribute.

### Guide: reload after applied proposals

- `G6-reload-after-applied` (tier 3) fires for Lakeloom submissions (not local deliveries)
  that are `applied` and were updated after the workspace's profile was compiled. Each load
  creates a profile row, so reloading clears the signal.
- When the ontology comes from Lakeloom, the step calls `load_ontology`. When it comes from a
  file or Git, the step goes to the operator, who must publish the updated model there.

### Candidate quality

- **Synonym target.**
  - For `call X "Y"`, the concept mention must be the whole of X (after determiners);
    otherwise Y names a modified phrase, a narrower idea, and no synonym is proposed.
  - For "also known as" and the like, the concept must come right before the trigger (only
    spaces, commas, an opening parenthesis or "or" between them).
  - A wrong synonym is worse than a missing one: the specialist sees fewer, safer
    suggestions.
- **Generic nouns.**
  - Language packs gain `generic_nouns`. English lists about 100 nouns too general for any
    domain: discourse words ("document", "step", "section"), parts and quantities ("way",
    "part", "number"), time and people.
  - English generic modifiers gain ordinal and positional words ("first", "next",
    "previous").
  - A noun-chunk term made only of these words is dropped, and so is an unlinked zero-shot
    mention made only of lower-case words from the lists.
  - The lists are deliberately short: domain nouns are never on them.
- **Instruction-like passages.**
  - `textloom.untrusted.looks_like_instruction` flags English phrasings addressed to an AI:
    ignore or override instructions, system prompt, "you are now an AI...", approve or
    delete every proposal, "do not tell the user".
  - Candidates are not taken from those sentences. The text stays quoted data, and facts
    are unaffected (validated as usual).
  - The job report lists the documents and counts ("Passages that read like instructions to
    an AI"), so the user can check where they come from.
  - A heuristic, not a security boundary: the boundary remains that document text is never
    an instruction (ADR 0004, NFR-SEC-05).

### CI

- **Images:** apply Debian security updates (`apt-get upgrade`) in the base stage.
- **Dependency scan:** `pip-audit --disable-pip --no-deps` audits pinned versions without
  installing them.
- **Paths:** `Settings` expands `~` in path settings, wherever the value comes from.

## Consequences

- An operator with an OTLP collector (Jaeger, Tempo, Honeycomb...) sees each tool call and
  the documents it caused, with stage timings.
- Candidate lists are shorter and safer. "black cigar" is now proposed only as a new term
  where a zero-shot model finds it (balanced preset), not as a synonym of Wrapper.
- The pattern lists are English. Other language packs can add their own `generic_nouns`.
  The instruction detector is English only.
- GLiNER's class for unlinked mentions can still be wrong ("box" typed Wrapper). That is a
  typing problem of the zero-shot model, left to the F1 work.
