"""Linguistic stage: sentences, tokens, lemmas, noun chunks with spaCy (TC-9, FR-ONT-06).

The pipeline comes from the language pack of the document's language (FR-EXT-11): English
uses ``en_core_web_sm`` (MIT); a language without a pack gets a blank tokenizer with a
sentencizer (fallback mode). Each text unit is processed separately, and sentence offsets are
global (into the document's canonical text).
"""

from __future__ import annotations

from typing import Any, ClassVar

from textloom.languages import get_pack
from textloom.pipeline.model import Sentence
from textloom.pipeline.runtime import Context, ModelLoader


def load_nlp(loader: ModelLoader, language: str) -> Any:
    """spaCy pipeline for a language, from its pack (licence policy honoured)."""
    return get_pack(language).load_pipeline(loader)


class LinguisticStage:
    name: ClassVar[str] = "linguistic"
    models: ClassVar[tuple[str, ...]] = ("spacy-en-sm",)
    inputs: ClassVar[tuple[str, ...]] = ("parsed_document",)
    outputs: ClassVar[tuple[str, ...]] = ("sentences", "tokens", "lemmas")
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        # Each unit is processed with the pipeline of its own language (ADR 0028).
        by_lang: dict[str, list[Any]] = {}
        for unit in ctx.doc.units:
            by_lang.setdefault(ctx.unit_language(unit.index), []).append(unit)
        parsed: dict[int, Any] = {}
        for lang, units in by_lang.items():
            nlp = load_nlp(self.loader, lang)
            for unit, sdoc in zip(units, nlp.pipe([u.text for u in units]), strict=True):
                parsed[unit.index] = sdoc
        for unit in ctx.doc.units:
            sdoc = parsed[unit.index]
            ctx.spacy_docs[unit.index] = sdoc
            for sent in sdoc.sents:
                text = sent.text
                if not text.strip():
                    continue
                ctx.sentences.append(
                    Sentence(
                        index=len(ctx.sentences),
                        unit=unit.index,
                        start=unit.start + sent.start_char,
                        end=unit.start + sent.end_char,
                        page=unit.page,
                        language=ctx.unit_language(unit.index),
                    )
                )
