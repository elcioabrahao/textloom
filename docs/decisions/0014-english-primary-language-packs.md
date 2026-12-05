# 0014. English first; other languages as plugin language packs

- Status: accepted
- Date: 2026-11-29
- Requirements: Q-5, FR-EXT-11, FR-ONT-06, TC-9
- Supersedes: [0011](0011-portuguese-spacy-model.md) (its framing of Portuguese as a v1 language)

## Context

Q-5 asked for English and Portuguese in v1, and M1 added Portuguese bits to the core (blank
spaCy pipeline, Portuguese articles, unit and month words, stop words). The project owner
clarified the scope: the open-source project ingests **primarily English documents**. Other
languages are welcome, best as plugins. spaCy is used for its English pipeline, matchers and
extension system, not for Portuguese.

## Decision

- **English is the primary language.** Defaults, tests, benchmarks and quality targets are
  English. The default install ships only the English pack (`en_core_web_sm`, MIT).
- **Other languages come as language packs** (FR-EXT-11): Python packages registered under
  the `textloom.languages` entry point. A pack provides
  - `code` (BCP 47, e.g. `pt`), the linguistic pipeline factory and the registry keys of the
    models it loads (with licences, so the licence policy still applies);
  - resources: leading articles and stop words, number/decimal conventions, date and month
    patterns, unit words, label-variant rules (plurals), NER label to class words.
- **Fallback without a pack:** tokens and sentences from a language-neutral tokenizer;
  lexical matching on lower-cased labels only; no values in local formats; the job report
  lists the documents processed in fallback mode.
- The Portuguese pieces added in M1 move out of the core into an example `pt` pack (CC BY-SA
  model opt-in, as in ADR 0011). Done in M2: see [0017](0017-language-pack-interface.md).

## Consequences

- The core gets simpler and English-focused; language code paths sit behind one interface.
- Moving the language resources into an English pack is M2 backlog work
  (`docs/backlog/m1-deferred.md`).
- Multilingual GLiNER (`gliner_multi-v2.1`) stays the default zero-shot model because it is
  also strong on English. An English-only model may replace it after benchmarking.
