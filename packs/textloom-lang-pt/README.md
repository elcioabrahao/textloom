# textloom-lang-pt — example Portuguese language pack

An example of a Textloom language pack (FR-EXT-11, ADR 0014, ADR 0017). It is **not** part
of the default install and is not a v1 commitment; it shows how a pack is written.

```bash
uv pip install -e packs/textloom-lang-pt
```

What it provides:

| Resource | Content |
| --- | --- |
| Pipeline | `pt_core_news_sm` (CC BY-SA 4.0, **opt-in**: add `CC-BY-SA-4.0` to `licences.opt_in`); otherwise `spacy.blank("pt")` with a sentencizer |
| Stop words, articles | for language detection and span trimming |
| Unit words | `polegadas`, `milímetros`, `meses`, `anos`, `minutos`, `horas`, `charutos` |
| NER words | `PER`, `ORG`, `LOC` mapped to class-label words |

Not provided: Portuguese dates ("12 de março de 2020"), label plural rules and the
pattern-based candidate generators (`candidate_patterns = False`); those documents still get
unlinked-mention, surface-form and co-occurrence candidates.

The `pt_core_news_sm` model must also be installed as a Python package
(`https://github.com/explosion/spacy-models/releases/tag/pt_core_news_sm-3.8.0`).
