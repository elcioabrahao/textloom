"""Linguistic stage: sentences, tokens, lemmas, noun chunks with spaCy (TC-9, FR-ONT-06).

English uses ``en_core_web_sm`` (MIT). Portuguese uses ``spacy.blank("pt")`` unless the
operator opted into ``pt_core_news_sm`` (CC BY-SA 4.0, ADR 0011). Each text unit is processed
separately, and sentence offsets are global (into the document's canonical text).
"""

from __future__ import annotations

from typing import Any, ClassVar

from textloom.errors import LicenceBlockedError, UpstreamUnavailableError
from textloom.pipeline.model import Sentence
from textloom.pipeline.runtime import Context, ModelLoader


def load_nlp(loader: ModelLoader, language: str) -> Any:
    """spaCy pipeline for a language, honouring the licence policy (ADR 0011)."""
    import spacy

    if language == "pt":
        try:
            return loader.get("spacy-pt-sm", lambda _e, _c: spacy.load("pt_core_news_sm"))
        except (LicenceBlockedError, UpstreamUnavailableError):
            return loader.memo("spacy-blank-pt", lambda: _blank(spacy, "pt"))
    if language not in ("en", "pt"):
        try:
            return loader.memo(f"spacy-blank-{language}", lambda: _blank(spacy, language))
        except ImportError:
            pass  # spaCy has no tokenizer for this language: fall back to English
    return loader.get("spacy-en-sm", lambda _e, _c: spacy.load("en_core_web_sm"))


def _blank(spacy: Any, lang: str) -> Any:
    nlp = spacy.blank(lang)
    nlp.add_pipe("sentencizer")
    return nlp


class LinguisticStage:
    name: ClassVar[str] = "linguistic"
    models: ClassVar[tuple[str, ...]] = ("spacy-en-sm",)
    optional_models: ClassVar[tuple[str, ...]] = ("spacy-pt-sm",)
    inputs: ClassVar[tuple[str, ...]] = ("parsed_document",)
    outputs: ClassVar[tuple[str, ...]] = ("sentences", "tokens", "lemmas")
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        nlp = load_nlp(self.loader, ctx.language)
        texts = [u.text for u in ctx.doc.units]
        for unit, sdoc in zip(ctx.doc.units, nlp.pipe(texts), strict=True):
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
                    )
                )
