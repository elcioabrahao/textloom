# 0003. Model and data licence policy

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-LIC-01, FR-LIC-02, FR-LIC-03, TC-9, NFR-OSS-02

## Context

Textloom is Apache-2.0 and meant for commercial and non-commercial use. The NLP ecosystem
mixes licences, sometimes within one family:

| Component | Licence as found on 2026-11-29 (re-verify) |
| --- | --- |
| Docling (code) | MIT; its models have their own licences |
| spaCy | MIT |
| Stanza | Apache-2.0; biomedical models CC BY-SA |
| Stanford CoreNLP | GPL v3+ |
| GLiNER v2.1 models (`urchade/gliner_*-v2.1`, `gliner_multi-v2.1`) | Apache-2.0 |
| GLiNER v0/v1 models (`gliner_base`, `gliner_multi`, …) | CC BY-NC 4.0 |
| GLiNER2 | Apache-2.0 (library and weights per its paper) |
| GLiNER-relex (`knowledgator/gliner-relex-*`) | **not confirmed** |
| GLiREL weights (`jackboyla/glirel-large-v0`) | CC BY-NC-SA 4.0 |
| Text2KGBench data | CC BY 4.0 |
| ACTER | CC BY-NC-SA |
| Text2KGBench-LettrIA data, Re-DocRED | **not confirmed** |

## Decision

1. A **model registry** (`src/textloom/models_registry.py` + config) lists every model with
   Hub ID, pinned revision, licence, where the licence was read, size and GPU need.
2. The **default configuration loads only permissive licences** (Apache-2.0, MIT, BSD,
   CC BY). Non-commercial or copyleft items need an operator opt-in
   (`allow_licences: [...]`) and are flagged in `get_server_info`, job reports and exported
   provenance. A blocked model returns `licence_blocked` with a hint.
3. **Stanford CoreNLP is never imported or shipped.** An optional adapter talks to a CoreNLP
   server the operator runs separately.
4. **Benchmark data** that is not clearly redistributable is fetched by scripts in
   `benchmarks/` at evaluation time and never committed. Results (numbers) are committed.
5. "Not confirmed" means "not in the default". Confirming a licence is a commit that updates
   this table in a new ADR and `THIRD_PARTY.md`.

## Consequences

- The default relation extractor may be weaker until a permissive zero-shot model is
  confirmed; the fallback is `DependencyMatcher` rules plus GLiNER2 (REQUIREMENTS Q-2).
- Evaluations with NC models are allowed and labelled as such.
