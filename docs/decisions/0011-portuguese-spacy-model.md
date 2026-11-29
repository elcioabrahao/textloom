# 0011. Portuguese linguistic model is opt-in

- Status: superseded by [0014](0014-english-primary-language-packs.md)
- Date: 2026-11-29
- Requirements: Q-5, FR-ONT-06, FR-LIC-02, TC-9

## Context

Q-5 asks for English and Portuguese. `spacy/en_core_web_sm` is MIT. `spacy/pt_core_news_sm` is
**CC BY-SA 4.0** (card metadata, 2026-11-29). Share-alike is not in the default permissive list
(ADR 0003).

## Decision

- English: `en_core_web_sm` 3.8.0, pinned as a wheel URL in the `models` dependency group
  (outside the published metadata, so the package stays uploadable to PyPI).
- Portuguese: by default `spacy.blank("pt")` plus a rule-based sentencizer, giving tokens and
  sentences but no lemmas, part-of-speech tags or dependencies. Lexical matching then uses
  lower-case forms and the compiler's variants; dependency rules are skipped for Portuguese
  text. An operator who adds `CC-BY-SA-4.0` to `licences.opt_in` and installs
  `pt_core_news_sm` gets the full pipeline. The registry reports the opt-in.
- Other languages fall back to `spacy.blank(<lang>)` when spaCy supports the language, else to
  the English pipeline. Best effort (Q-5).
- GLiNER mentions use the multilingual `gliner_multi-v2.1`, so zero-shot mentions work for
  Portuguese in the default configuration.

## Consequences

Portuguese recall in the `rules` and `precise` presets is lower without lemmas. The benchmark
is English-only, so the headline numbers are unaffected.
