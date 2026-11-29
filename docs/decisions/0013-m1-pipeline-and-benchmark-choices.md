# 0013. M1 pipeline and benchmark choices

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-EXT-01..09, FR-EVAL-01..03, FR-GDE-05, TC-12, NFR-DEP-02

## Context

Building M1 left several open choices. The specification did not settle them, or the installed
libraries behaved differently than it assumed (§0.4).

## Decisions

1. **Two kinds of mention.** A *concept mention* names an ontology concept, and the concept
   IRI is the fact's subject or object (glossary-style ontologies such as the cigars model).
   An *entity mention* is a named thing typed by a class: the fact uses a deterministic
   individual IRI (`urn:textloom:<workspace>:entity/<slug>`) and gets a class-assertion fact
   (Text2KGBench, most real ontologies).
2. **GLiNER labels.** The labels are the classes in some property's domain or range, or every
   concept when there are at most 60, in batches of 25. Label *names* are the default prompt.
   gliner 0.2.30 replaces the label with the description when a mapping is passed, and
   `gliner_multi-v2.1` was trained on short names, so `gliner_descriptions: true` is an
   option, not the default.
3. **Relations.** GLiNER-relex runs its own entity detection: class labels plus literal labels
   (number, date, year, text). Heads and tails are aligned to existing mentions by overlap,
   and unaligned spans become typed entities or literals. `input_spans` was tried first, but it
   cannot produce string literals or names the earlier stages missed.
4. **Rules.** Cue words of the property label (by lemma) between two mentions, with an
   inverse form ("the director of B is A"). Plus a *type-signature* rule: a pair whose types
   fit exactly one declared relation gets it at score 0.5. The `rules` benchmark system adds
   spaCy NER typed by label words (`mentions_ner`). It is a baseline, not tuned.
5. **Values.** A literal binds to one property only: the best score (cue words, unit match),
   then the nearest cue. A cue with another literal in between is ignored. Integers
   1000–2100 count as years for year/date ranges. The subject may come from up to one sentence
   before (FR-EXT-06) when the sentence has none that the domain allows.
6. **Exact beats lemma.** On the same span, labels matched exactly win over labels matched by
   lemma ("Vitolas" names `Vitolas`, not `Vitola`).
7. **Preview stays lexical** in the MCP server (ADR 0007). The real pipeline imports torch,
   which the server must never load (TC-12). Running the preview as a short worker job is
   deferred.
8. **Models are pre-downloaded** with `textloom models download` (safetensors and configs at
   the pinned revisions). With `TEXTLOOM_ENV=production` the loader sets `HF_HUB_OFFLINE=1`,
   so a missing model fails fast with `upstream_unavailable` instead of downloading
   (NFR-DEP-02). `gliner_multi-v2.1` fetches `microsoft/mdeberta-v3-base` (MIT) transitively,
   so it is registered too. The spaCy pipelines are wheels in the `models` dependency group,
   outside the published metadata.
9. **Benchmark metrics** re-implement Text2KGBench's `run_eval.py` (commit `50a3d255`):
   per-sentence set matching after lowercasing and removing spaces and underscores,
   relation-filtered precision, OC/RH over all system triples, and SH/OH by stemmed substring.
   NLTK's `NLTKWordTokenizer` replaces `word_tokenize`, which needs the Punkt data download.
10. **llm-only baseline:** ontology concepts and relations (with domain and range) plus the
    first two training examples of the ontology, structured output, effort `low`, model
    `claude-haiku-5-5` (the user's choice). No validation is applied, as in Text2KGBench.
    Prices come from the Claude API reference of 2026-11-29.
11. **`default_preset`** is operator configuration. The guide proposes it in `create_workspace`.

## Consequences

- First CI-subset numbers are low for the zero-shot systems (see `docs/benchmarks/results/`).
  They are a baseline for M3 work (thresholds, label prompts, relation post-processing).
- The scripted-agent and job tests use `precise` (spaCy only), and the `models` tests cover
  `balanced`.
