"""Example Portuguese language pack for Textloom (FR-EXT-11, ADR 0014, ADR 0017)."""

from __future__ import annotations

from types import MappingProxyType

from textloom.languages import ENGLISH, LanguagePack
from textloom.models_registry import ModelEntry

SPACY_PT_SM = ModelEntry(
    key="spacy-pt-sm",
    hub_id="spacy/pt_core_news_sm",
    revision="3.8.0",
    licence="CC-BY-SA-4.0",
    licence_source="https://huggingface.co/spacy/pt_core_news_sm (card metadata)",
    verified_on="2026-11-29",
    size_mb=13,
    gpu="no",
    used_by="linguistic (Portuguese pack, opt-in; default is spacy.blank('pt'))",
)

_EN = ENGLISH.ner_class_words

PACK = LanguagePack(
    code="pt",
    name="Portuguese (example pack)",
    pipeline_models=(SPACY_PT_SM.key,),
    blank_fallback=True,
    models=(SPACY_PT_SM,),
    stopwords=frozenset(
        "o a os as de do da dos das e que em um uma para com não por se na no mais como é são "
        "ao pelo pela também".split()
    ),
    articles=("o", "a", "os", "as", "um", "uma"),
    units=MappingProxyType(
        {
            "polegadas": ("inch", 1.0),
            "polegada": ("inch", 1.0),
            "milímetros": ("inch", 1 / 25.4),
            "meses": ("month", 1.0),
            "mês": ("month", 1.0),
            "anos": ("month", 12.0),
            "ano": ("month", 12.0),
            "minutos": ("minute", 1.0),
            "horas": ("minute", 60.0),
            "charutos": ("cigars", 1.0),
        }
    ),
    # pt_core_news_sm labels; the words are looked up in the ontology's class labels.
    ner_class_words=MappingProxyType(
        {"PER": _EN["PERSON"], "ORG": _EN["ORG"], "LOC": _EN["GPE"] + _EN["LOC"]}
    ),
)
