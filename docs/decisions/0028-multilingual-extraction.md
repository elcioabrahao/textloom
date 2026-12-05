# 0028. Multilingual extraction, measured on natively written text

- Status: accepted (owner decision, 2026-12-05: M3 item 11)
- Date: 2026-12-05
- Requirements: FR-EXT-11, FR-ONT-06, FR-DOC-04, FR-EXT-05, FR-GDE-*, FR-EVAL-01; amends ADR
  0014 and ADR 0017

## Context

The owner asked for Textloom to extract efficiently from documents in many languages, not
only English, with guide steps that ask whether this is needed and whether to detect the
languages before extraction, tested on text in other languages, **without translating our
texts** (a translation carries the translator's style and biases the test).

What the code did before (2026-12-05):

- language detection by stop words knew only English, Portuguese, Spanish and installed
  packs; anything else came back `None` and was **processed as English** (not even reported
  in fallback mode);
- one language per document;
- lexical matching used the labels of every language at once; the zero-shot models and the
  relation cue rules always got the **English** names of classes and properties; property
  labels in other languages were dropped by the profile compiler;
- month names only from packs (English); no handling of scripts written without spaces;
- the workspace options `domain_range: soft` and `adjudicate_pairs: typed`, documented in the
  README, reached only the benchmark harness, never a workspace's jobs;
- GLiNER (mentions and relations) splits text into words with `\w+(?:[-_]\w+)*|\S` before
  its transformer runs, and predicts spans over those words. Python's `\w` does not include
  combining marks, so Devanagari words fell apart at every vowel sign ("पर्वत" → "पर", "्",
  "वत"): **no Hindi entity could ever be found**, and the same holds for every Indic script,
  Thai and Arabic with diacritics. Text without spaces (Chinese, Japanese) was one "word" per
  clause, so no entity shorter than a clause could be found.

## Decision

### Measurement first: RED^fm, natively written text

- **Benchmark** `textloom bench redfm` (`evaluation/redfm.py`): RED^fm (Babelscape, ACL 2023,
  CC BY-SA 4.0), relation extraction on Wikipedia passages written in each language, with
  Wikidata-aligned triples revised by humans: **ar, de, en, es, fr, it, zh** are the quality
  target of the release (owner, 2026-12-05). **Silver** languages, reported without a target:
  **ru** and **hi** from SRED^fm (same method, no human revision; only RED^fm's 32 relations
  kept) and **uk**, for which no usable dataset exists (SMiLER's Ukrainian part: ~1k
  sentences, 7 relations, machine-translated entities), built by
  `benchmarks/build_uk_silver.py` with SRED^fm's method without its NLI filter: Ukrainian
  Wikipedia intros at pinned revisions (manifest committed, text never), a gold triple is a
  Wikidata statement whose object is linked from the passage (the link text is the inflected
  surface form) or, for dates, whose year is written in it.
- **One ontology** for all languages, `benchmarks/ontologies/redfm-wikidata.ttl` (committed;
  Wikidata labels are CC0): the 32 properties and one class per RED^fm entity type, with
  Wikidata labels, aliases and descriptions in the ten languages; domains and ranges from the
  RED^fm *train* split (types with ≥ 10 % of a relation's subjects/objects).
- **Label modes** measure the same text with an English-only ontology (`en`), with labels in
  the passage's language too (`native`), or with every language (`all`).
- **Metric**: per passage, Text2KGBench's convention (predictions whose relation is not a gold
  relation of the passage are ignored, since RED^fm triples are not exhaustive); arguments
  matched without language rules (casefold, NFKC, punctuation removed; equal, or one contains
  the other and is at least half its length; dates by year). Comparisons across languages
  mix language and content; the report therefore also gives each language's ratio to the
  llm-only baseline on the same passages.

### Reading text in any language

- **Detection** (`stages/language.py`): py3langid (BSD-3-Clause, 4.6 MB, in the core install
  because the server's lexical preview parses text) restricted to the ~90 languages with an
  ISO 639-1 code. Measured on 300 RED^fm/SRED^fm passages per language: 98.6–100 % correct
  (lingua, Apache-2.0 but 170 MB, did as well or worse); its dialect classes (Wu for Chinese,
  Extremaduran for Spanish) are excluded. Every text unit with ≥ 40 letters gets its own
  language; shorter ones inherit a neighbour's; a document's language is the one with most
  letters, and `ParsedDocument.languages` keeps the shares (mixed documents). Text too short
  to tell is the only case that defaults to English.
- **Per-unit processing**: sentences carry their unit's language; the linguistic stage, the
  lexical matcher, values, NER typing, candidates, lemmas and reference resolution use it.
- **Labels by language** (FR-ONT-06, `ontology/labels.py`): text in a language is matched with
  the labels in that language and the untagged ones; a concept without a label there keeps
  all its labels. The profile now keeps property labels and alternative labels by language
  (compiler 0.2.0). Relation cue words come from the property's labels and alternative labels
  in that language (minus stop words and words under three letters, or four letters when the language has no stop-word list, so "aus" and "von" are not cues); a property with only
  its main label keeps exactly its old cues.
- **Names for the zero-shot models stay English by default** (`label_language: english`;
  `text` gives them the names in the text's language). Measured on RED^fm (CI subset):
  native names to GLiNER and GLiNER-relex lower F1 in every language (German 0.299 → 0.104,
  Russian 0.145 → 0.030, Chinese 0.059 → 0.000); the multilingual models read text in any
  language but were trained with English labels. Native labels still help where the text is
  read directly (lexical matching, relation cues: French 0.097 → 0.135).
- **GLiNER word splitting** (`stages/gliner_words.py`): the loaded models' whitespace splitter
  is replaced by one that keeps combining marks inside words and makes each character of the
  scripts written without spaces a word. Latin and Cyrillic text splits exactly as before.
  Checked directly: "ह्वांगशान", "अनहुई प्रांत", "黄山", "安徽省" are now found; Thai still gets
  nothing (single Thai characters carry too little for the model), a known limit.
- **Fallback without a pack**: month names from CLDR through Babel (BSD-3-Clause, worker
  extra) in running-text and stand-alone forms ("октября", "березня"); day numbers followed
  by a dot ("3. März"); the CJK `年月日` form for every language; scripts written without
  spaces (zh, ja, th, lo, km, my, bo) tokenised by character when spaCy needs an extra
  segmenter, and their relation cues matched as substrings.

### The guide

- Workspace **options** (`update_workspace(options=...)`, validated): `domain_range`,
  `adjudicate_pairs`, `label_language` (part of the pipeline hash and of the jobs' pipeline,
  which fixes the README gap above), and the user's answers `multilingual` and
  `detect_languages_first`.
- **`survey_languages`** (two calls): a job of kind `survey` with an empty stage list, so
  workers only parse; documents get `language` and `languages`; the report lists documents by
  language, mixed documents and languages without a pack. Survey jobs never count as
  extraction jobs (review, guide, latest job).
- **G15**: ask the language question until answered (tier 3, before the first preview);
  suggest the survey when asked for and some documents were never read, and hold the first
  full run until it finishes; point at corpus languages (≥ 5 % of documents) where under half
  of the concepts have a label (tier 4; actionable in Lakeloom); say which languages are read
  in fallback mode (operator). `start_here` and `extract_from_corpus` mention the question.

## Consequences

- Results per language are in `docs/benchmarks/results/2026-12-05-ci-multilingual.md`.
- The profile hash changes for every ontology (compiler 0.2.0): workspaces see "the profile
  changed" once and are asked to preview again.
- English results are unchanged on the Text2KGBench CI subset (regression gate).
- Pattern-based term suggestions (Hearst, "also known as") remain English; other languages
  get unlinked mentions, new surface forms and co-occurrence until a pack adds patterns.
- The Ukrainian set depends on Wikimedia's API at evaluation time (about 60 requests).
