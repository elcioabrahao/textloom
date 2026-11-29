"""Rule-based entity mentions from spaCy NER (the ``rules`` baseline; FR-EVAL-02 b).

spaCy's entity labels (PERSON, ORG, GPE, ...) are typed with an ontology class whose label
contains one of a few words per spaCy label ("person", "human", "organisation", "city", ...).
Transparent and cheap; no learned model beyond the spaCy pipeline. Dates and numbers are left
to the ``values`` stage.
"""

from __future__ import annotations

from typing import Any, ClassVar

from textloom.pipeline.model import Mention, mention_id, trim_span
from textloom.pipeline.runtime import Context, ModelLoader

WORDS: dict[str, tuple[str, ...]] = {
    "PERSON": (
        "person",
        "human",
        "people",
        "artist",
        "writer",
        "player",
        "actor",
        "politician",
        "astronaut",
        "scientist",
        "leader",
        "character",
    ),
    "ORG": (
        "organisation",
        "organization",
        "company",
        "team",
        "club",
        "university",
        "party",
        "band",
        "airline",
        "publisher",
        "school",
        "institution",
    ),
    "GPE": ("country", "city", "place", "location", "state", "region", "settlement", "town"),
    "LOC": ("place", "location", "region", "mountain", "river", "lake", "continent"),
    "FAC": ("building", "airport", "monument", "facility", "stadium", "bridge"),
    "NORP": ("ethnic group", "nationality", "religion", "language"),
    "WORK_OF_ART": ("film", "book", "work", "song", "album", "painting", "written work"),
    "EVENT": ("event", "war", "battle", "election", "competition"),
    "PRODUCT": ("product", "automobile", "vehicle", "car", "aircraft", "ship", "software"),
    "LANGUAGE": ("language",),
}


def type_for(
    label: str, classes: list[tuple[str, str]], weight: dict[str, int] | None = None
) -> str | None:
    """The class for a spaCy label: among classes whose label contains one of the label's
    words, the one taking part in most relations (the ontology's central class), then the
    earliest word."""
    found: list[tuple[int, int, str]] = []
    for rank, word in enumerate(WORDS.get(label, ())):
        for cls_label, iri in classes:
            words = cls_label.replace("_", " ").split()
            if word == cls_label or word in words:
                found.append((-(weight or {}).get(iri, 0), rank, iri))
    return min(found)[2] if found else None


class NerMentionsStage:
    name: ClassVar[str] = "mentions_ner"
    models: ClassVar[tuple[str, ...]] = ("spacy-en-sm",)
    inputs: ClassVar[tuple[str, ...]] = ("tokens",)
    outputs: ClassVar[tuple[str, ...]] = ("mentions",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        import re

        classes = sorted(
            (re.sub(r"([a-z])([A-Z])", r"\1 \2", c.pref_label).lower(), c.iri)
            for c in ctx.profile.body.concepts
            if c.pref_label
        )
        weight: dict[str, int] = {}
        for r in ctx.profile.body.relations:
            for c in {*r.domain, *r.range}:
                weight[c] = weight.get(c, 0) + 1
        for unit in ctx.doc.units:
            sdoc = ctx.spacy_docs.get(unit.index)
            if sdoc is None:
                continue
            for ent in sdoc.ents:
                iri = type_for(ent.label_, classes, weight)
                if iri is None:
                    continue
                start, end = trim_span(
                    ctx.doc.text, unit.start + ent.start_char, unit.start + ent.end_char
                )
                sent = ctx.sentence_of(start)
                ctx.mentions.append(
                    Mention(
                        id=mention_id(ctx.doc.sha256, start, end, "rules"),
                        start=start,
                        end=end,
                        text=ctx.doc.text[start:end],
                        sentence=sent.index if sent else 0,
                        page=unit.page,
                        extractor="rules",
                        score=0.6,
                        entity_class=iri,
                    )
                )
