"""Labels by the language of the text (FR-ONT-06; ADR 0028).

A multilingual ontology has labels tagged ``@en``, ``@de``, ``@zh``... Text in a language uses
the labels in that language and the untagged ones. A concept or property without a label in
that language falls back to all its labels (or its English preferred label for names shown
to models), so it can still be found when its name does not change across languages
("Nikon", "UNESCO") and multilingual models can still read it.
"""

from __future__ import annotations

from textloom.ontology.profile import ConceptEntry, Pattern, RelationEntry, ValueExtractor


def _base(lang: str | None) -> str:
    return (lang or "").split("-")[0].lower()


def patterns_for(concept: ConceptEntry, language: str) -> list[Pattern]:
    """Lexical patterns of a concept for text in ``language``."""
    lang = _base(language)
    own = [p for p in concept.patterns if _base(p.lang) in (lang, "")]
    tagged_here = any(_base(p.lang) == lang for p in concept.patterns)
    return own if tagged_here else list(concept.patterns)


def _in(labels: dict[str, list[str]], lang: str) -> list[str]:
    return [x for k, xs in sorted(labels.items()) if _base(k) == lang for x in xs]


def concept_name(concept: ConceptEntry, language: str) -> str | None:
    """The name of a concept for a model reading text in ``language``: its preferred label in
    that language, else the preferred label of the profile (English first)."""
    here = _in(concept.labels, _base(language))
    return here[0] if here else concept.pref_label


def property_names(prop: RelationEntry | ValueExtractor, language: str) -> list[str]:
    """Labels and alternative labels of a property in ``language``; the profile's label when
    it has none in that language."""
    lang = _base(language)
    names = _in(prop.labels, lang) + _in(prop.alt_labels, lang)
    return list(dict.fromkeys(names)) if names else [prop.label]


def property_name(prop: RelationEntry | ValueExtractor, language: str) -> str:
    """The main label of a property in ``language`` (the profile's label when none)."""
    here = _in(prop.labels, _base(language))
    return here[0] if here else prop.label
