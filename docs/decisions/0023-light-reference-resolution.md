# 0023. Light reference resolution for relation arguments

- Status: accepted
- Date: 2026-12-05
- Requirements: FR-EXT-02, FR-EXT-06 (coreference MAY), FR-EXT-11

## Context

The M3 item 2 funnel showed facts whose subject is a weak reference to an entity named in the
text: "It", "He", "College" for *AWH Engineering College*, "Airport" for *Abilene Regional
Airport*, a title without its article ("Flame of Love"). Such facts are poor in the product
as well as in the benchmark. A full coreference model (FR-EXT-06, a MAY plugin) is still
deferred; a small rule set covers the common cases.

## Decision

After the relation candidates are made (option `resolve_references`, on by default):

1. A **class word preceded by proper nouns** in the same sentence (spaCy `PROPN`, so no
   capitalisation rules in the core) becomes a named mention of that class
   (`extractor: proper_name`), unless an entity mention already covers it.
2. A subject or object **covered by a longer named mention** in the same sentence takes it.
3. A **class word** (its text without articles is a class label, or linking tied it to a
   class) takes the nearest named mention of that class in the same or the previous
   sentence. Without one it stays, so facts about concepts ("Aging lasts 18 months") are
   unchanged.
4. A **pronoun** (new language-pack field `pronouns`; English: it, he, she, they, him, her,
   them) takes the first named mention of the nearest earlier sentence, preferring those
   whose types fit the relation's domain.

A resolution never relates an entity to itself and never touches values; the fact's
evidence stays the passage where the relation was read. Also, `trim_span` keeps a
capitalised article inside a sentence ("... The Flame of Love stars ..."), where it belongs to
a title; a lower-case or sentence-initial article is still dropped.

## Consequences

- CI subset: hybrid F1 0.094 → 0.107, hybrid-soft 0.179 → 0.207; the cigars gold tests are
  unchanged.
- Packs without `pronouns` get no pronoun resolution; the field defaults to empty, so
  existing packs keep working.
- Remaining naming misses are mostly benchmark conventions not present in the text
  (`Mermaid_(Train_song)`) and comma-joined place names ("Frederick, Maryland").
