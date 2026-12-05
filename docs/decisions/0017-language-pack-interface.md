# 0017. Language-pack interface

- Status: accepted
- Date: 2026-12-05
- Requirements: FR-EXT-11, FR-ONT-06, FR-DOC-04, FR-LIC-01, TC-9, TC-12

## Context

ADR 0014 made English the primary language and other languages plugins, but left the shape of
a pack open. M1 had language resources scattered through the stages: articles in `linking`
and `pipeline.model`, unit words and month names in `values`, NER-to-class words in
`mentions_ner`, plural rules in the ontology compiler, generic modifiers and unit words in
`candidates`, and Portuguese special cases in `linguistic` and the model registry.

## Decision

- **A pack is a frozen dataclass**, `textloom.languages.LanguagePack`: `code`, `name`,
  `pipeline_models` (registry keys tried in order), `blank_fallback`, `models` (extra
  `ModelEntry`s), `stopwords`, `articles`, `units`, `months`, `ner_class_words`,
  `generic_modifiers`, `candidate_patterns`, and two overridable methods,
  `label_variants(text)` and `load_pipeline(loader)`. Plain data is easy to write and to
  review; subclassing covers the rest. The module imports spaCy only inside
  `load_pipeline`, so the server can use the resources without the NLP extra.
- **Discovery**: entry point group `textloom.languages`; the value is a pack or a
  zero-argument callable returning one. English is built in and always present (also
  registered as an entry point). A plugin that fails to load is logged and skipped.
  `register_pack` exists for embedding applications and tests.
- **Models**: a pack's `models` join the model registry (`all_entries()`), so the licence
  policy applies to them exactly as to core models. `spacy-pt-sm` left the core registry.
- **Unknown language**: `None` (detection unsure) means English, the primary language. A
  detected language without a pack gets `fallback_pack(code)`: `spacy.blank(code)` (or
  `xx`) with a sentencizer, lower-case label matching, unit symbols only, no months, no
  pattern-based candidates. The pipeline records `language_mode = fallback`, adds a note, and
  the job report lists those documents (`documents_in_language_fallback`).
- **Detection keeps a few identification-only stop-word lists** (pt, es) in the core.
  Recognising a language is not supporting it; without them a Portuguese document would be
  read as English instead of being reported in fallback mode.
- **Cross-language resources are unions** where the text's language is not known: articles
  for span trimming and label normalisation (labels carry no language in `normalise_surface`)
  and unit surfaces for conversion. Extraction itself uses the document's pack.
- **Candidate text patterns stay in `stages/candidates.py`** as the English implementation,
  gated by `candidate_patterns`. Moving each regex into the pack is deferred until a second
  language actually implements them.
- **The Portuguese example pack** lives in `packs/textloom-lang-pt` (separate distribution,
  not installed by default). It carries the M1 Portuguese resources and the opt-in
  `pt_core_news_sm` entry.

## Consequences

- The core no longer contains Portuguese processing; an English-only install behaves as
  before for English documents (all tests unchanged).
- The compiled profile depends on the installed packs (label variants), so installing a pack
  can change a profile hash. Acceptable: profiles are recompiled per server.
- Follow-up: a guide signal for documents processed in fallback mode (today only in the job
  report); date patterns with connecting words ("12 de março de 2020") need a pack hook.
