"""The language-pack interface (FR-EXT-11, ADR 0014, ADR 0017).

A pack holds everything language-specific: the linguistic pipeline and the registry keys of
the models it loads, plus small resources (stop words, articles, unit words, month names,
label-variant rules, NER-label-to-class words). The core stays language-neutral and asks the
pack of the document's language. This module never imports spaCy at import time, so the MCP
server can use the resources without the NLP extra (TC-12).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from textloom.errors import LicenceBlockedError, UpstreamUnavailableError

if TYPE_CHECKING:
    from textloom.models_registry import ModelEntry
    from textloom.pipeline.runtime import ModelLoader

#: Unit symbols every pack understands: surface -> (canonical unit, factor to canonical).
NEUTRAL_UNITS: Mapping[str, tuple[str, float]] = MappingProxyType(
    {
        '"': ("inch", 1.0),
        "″": ("inch", 1.0),
        "mm": ("inch", 1 / 25.4),
        "cm": ("inch", 1 / 2.54),
        "min": ("minute", 1.0),
        "%": ("percent", 1.0),
    }
)


def _empty_units() -> Mapping[str, tuple[str, float]]:
    return MappingProxyType({})


def _empty_months() -> Mapping[str, int]:
    return MappingProxyType({})


def _empty_ner() -> Mapping[str, tuple[str, ...]]:
    return MappingProxyType({})


@dataclass(frozen=True)
class LanguagePack:
    """Language resources and pipeline for one language (BCP 47 ``code``).

    Subclass to change behaviour (``label_variants``, ``load_pipeline``); plain resources are
    fields. ``models`` are extra registry entries the pack brings, so the licence policy
    applies to them as to core models (FR-LIC-*).
    """

    code: str
    name: str
    #: Registry keys of spaCy pipelines, tried in order (licence policy honoured).
    pipeline_models: tuple[str, ...] = ()
    #: When no pipeline model can be loaded, use ``spacy.blank(code)`` + sentencizer.
    blank_fallback: bool = True
    models: tuple[ModelEntry, ...] = ()
    stopwords: frozenset[str] = frozenset()
    articles: tuple[str, ...] = ()
    #: Unit words in this language; merged over ``NEUTRAL_UNITS`` by ``all_units``.
    units: Mapping[str, tuple[str, float]] = field(default_factory=_empty_units)
    months: Mapping[str, int] = field(default_factory=_empty_months)
    #: spaCy NER label -> words looked for in ontology class labels.
    ner_class_words: Mapping[str, tuple[str, ...]] = field(default_factory=_empty_ner)
    #: Modifiers that make a noun chunk too generic to be a term ("other", "popular").
    generic_modifiers: frozenset[str] = frozenset()
    #: Derivational suffixes, longest first: a relation cue matches a word of the same family
    #: ("composer" ~ "composed") when both reduce to the same stem. Empty: exact match only.
    derivational_suffixes: tuple[str, ...] = ()
    #: Personal pronouns that can stand for a named entity ("it", "he"); reference
    #: resolution of relation arguments uses them (ADR 0023). Empty: no pronoun resolution.
    pronouns: frozenset[str] = frozenset()
    #: The pack supports the pattern-based candidate generators (synonym, Hearst, noun
    #: chunks, definitional passages). Packs without them still get unlinked mentions,
    #: new surface forms and co-occurrence.
    candidate_patterns: bool = False
    #: True for the language-neutral fallback used when no pack is installed.
    fallback: bool = False

    def all_units(self) -> dict[str, tuple[str, float]]:
        return {**NEUTRAL_UNITS, **self.units}

    def unit_words(self) -> frozenset[str]:
        return frozenset(u for u in self.all_units() if u.isalpha())

    def label_variants(self, text: str) -> list[str]:
        """Matching variants of an ontology label (lower case; packs add plurals)."""
        return [text.lower()]

    def load_pipeline(self, loader: ModelLoader) -> Any:
        """The spaCy pipeline for this language, honouring the licence policy."""
        import spacy

        for key in self.pipeline_models:
            try:
                return loader.get(key, lambda e, _c: spacy.load(e.hub_id.rsplit("/", 1)[-1]))
            except (LicenceBlockedError, UpstreamUnavailableError):
                if not self.blank_fallback and key == self.pipeline_models[-1]:
                    raise
        return loader.memo(f"spacy-blank-{self.code}", lambda: blank_pipeline(self.code))


def blank_pipeline(code: str) -> Any:
    """``spacy.blank`` with a sentencizer; the multi-language tokenizer if spaCy has none."""
    import spacy

    try:
        nlp = spacy.blank(code)
    except ImportError:
        nlp = spacy.blank("xx")
    nlp.add_pipe("sentencizer")
    return nlp


def fallback_pack(code: str) -> LanguagePack:
    """Language-neutral processing for a language without a pack (FR-EXT-11): tokens and
    sentences only, lower-case lexical matching, unit symbols but no unit words or months."""
    return LanguagePack(code=code, name=f"fallback ({code})", fallback=True)
