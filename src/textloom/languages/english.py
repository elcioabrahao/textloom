"""The built-in English pack (ADR 0014): ``en_core_web_sm`` (MIT) and English resources."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from textloom.languages.base import LanguagePack

_MONTHS = (
    "january february march april may june july august september october november december"
).split()

NER_CLASS_WORDS: dict[str, tuple[str, ...]] = {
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


@dataclass(frozen=True)
class EnglishPack(LanguagePack):
    def label_variants(self, text: str) -> list[str]:
        """Lower case plus a simple English plural of the last word."""
        out = {text.lower()}
        if not text or not text[-1].isalpha():
            return sorted(out)
        words = text.lower().split()
        last = words[-1]
        if last.endswith("s"):
            return sorted(out)  # already plural or a mass noun: no guess
        if last.endswith("y") and len(last) > 2 and last[-2] not in "aeiou":
            plural = last[:-1] + "ies"
        elif last.endswith(("x", "z", "ch", "sh")):
            plural = last + "es"
        else:
            plural = last + "s"
        out.add(" ".join([*words[:-1], plural]))
        return sorted(out)


ENGLISH = EnglishPack(
    code="en",
    name="English",
    pipeline_models=("spacy-en-sm",),
    blank_fallback=False,
    stopwords=frozenset(
        (
            "the and of to in is a that it for with as was on are be by this from or an which "
            "its at not have has but they their"
        ).split()
    ),
    articles=("the", "a", "an"),
    units=MappingProxyType(
        {
            "inches": ("inch", 1.0),
            "inch": ("inch", 1.0),
            "in": ("inch", 1.0),
            "millimetres": ("inch", 1 / 25.4),
            "millimeters": ("inch", 1 / 25.4),
            "millimetre": ("inch", 1 / 25.4),
            "millimeter": ("inch", 1 / 25.4),
            "centimetres": ("inch", 1 / 2.54),
            "centimeters": ("inch", 1 / 2.54),
            "months": ("month", 1.0),
            "month": ("month", 1.0),
            "years": ("month", 12.0),
            "year": ("month", 12.0),
            "minutes": ("minute", 1.0),
            "minute": ("minute", 1.0),
            "hours": ("minute", 60.0),
            "hour": ("minute", 60.0),
            "cigars": ("cigars", 1.0),
            "percent": ("percent", 1.0),
        }
    ),
    months=MappingProxyType({m: i for i, m in enumerate(_MONTHS, 1)}),
    ner_class_words=MappingProxyType(NER_CLASS_WORDS),
    generic_modifiers=frozenset(
        (
            "other most more many every popular classic typical common good great best new old "
            "long short small large big very certain various several same different similar "
            "main whole entire little own almost such some any each few previous prior above "
            "following next last first second third final initial further additional general"
        ).split()
    ),
    generic_nouns=frozenset(
        (
            # Things, parts and quantities of anything.
            "thing something anything everything nothing one way part kind type sort lot "
            "number amount example case point fact idea aspect matter detail feature level "
            "form use need issue problem question answer result reason purpose end side top "
            "bottom front back area range set group couple pair piece bit deal variety "
            # Time and people in general.
            "time year day week month moment while people person man woman someone everyone "
            # Discourse about the text itself.
            "document text sentence paragraph page section chapter word note information "
            "data instruction step look list item content message summary introduction "
            "conclusion title heading table figure reference"
        ).split()
    ),
    pronouns=frozenset("it he she they him her them".split()),
    derivational_suffixes=(
        "ations",
        "ation",
        "ition",
        "ating",
        "ated",
        "ates",
        "ings",
        "ing",
        "ers",
        "ors",
        "ion",
        "er",
        "or",
        "ed",
        "es",
        "e",
        "s",
    ),
    candidate_patterns=True,
)
