"""Language identification for documents and text units (FR-DOC-04, FR-EXT-11; ADR 0028).

``py3langid`` (BSD-3-Clause; a langid.py fork with its naive Bayes model) restricted to the
languages with a two-letter ISO 639-1 code (its other classes are dialects and minority
languages that pull Chinese towards Wu or Spanish towards Extremaduran). Measured on natively
written RED^fm passages in ten languages: 98.6-100 % correct per passage, under 0.2 ms each
(ADR 0028).

Every text unit with enough letters gets its own language; shorter units (headings, labels,
numbers) take the language of the nearest preceding unit, else the next one, else the
document's. The document's language is the one with most letters. A language without a pack
is processed in fallback mode and reported; nothing is assumed to be English except text too
short to tell (no letters to extract from).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from functools import cache
from typing import Any, cast

#: Letters a unit needs for its own language; shorter units inherit a neighbour's.
MIN_LETTERS = 40
#: Below this posterior probability the guess is ignored (the unit inherits).
MIN_PROBABILITY = 0.6
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


@cache
def _identifier() -> Any:
    import py3langid.langid as langid

    model = cast(Any, langid)
    model.classify("")  # loads the bundled model into langid.IDENTIFIER
    ident = model.IDENTIFIER
    codes = [str(c) for c in cast(list[Any], ident.nb_classes)]
    ident.set_languages([c for c in codes if len(c) == 2])
    return ident


def letters(text: str) -> int:
    return len(_LETTER.findall(text))


def identify(text: str) -> tuple[str, float] | None:
    """(ISO 639-1 code, posterior probability) or ``None`` when there is too little text."""
    if letters(text) < MIN_LETTERS:
        return None
    ranked = _identifier().rank(text[:20000])
    top = ranked[0][1]
    prob = 1.0 / sum(math.exp(score - top) for _, score in ranked)
    return ranked[0][0], prob


def detect_language(text: str) -> str | None:
    """The language of a whole text, or ``None`` when it is too short to tell."""
    got = identify(text)
    return got[0] if got and got[1] >= MIN_PROBABILITY else None


def unit_languages(texts: list[str], document: str | None = None) -> list[str | None]:
    """One language per unit: its own when it has enough text, else the nearest preceding
    unit's, else the next one's, else ``document``."""
    own: list[str | None] = []
    for text in texts:
        got = identify(text)
        own.append(got[0] if got and got[1] >= MIN_PROBABILITY else None)
    out: list[str | None] = []
    last: str | None = None
    for i, lang in enumerate(own):
        if lang is not None:
            last = lang
            out.append(lang)
            continue
        if last is None:
            last_next = next((x for x in own[i + 1 :] if x is not None), None)
            out.append(last_next or document)
        else:
            out.append(last)
    return out


def language_shares(texts: list[str], languages: list[str | None]) -> dict[str, float]:
    """Share of letters per language, largest first (rounded to 4 places)."""
    count: Counter[str] = Counter()
    for text, lang in zip(texts, languages, strict=True):
        if lang:
            count[lang] += letters(text)
    total = sum(count.values())
    if not total:
        return {}
    return {k: round(v / total, 4) for k, v in count.most_common()}


def annotate(units: list[Any], text: str) -> tuple[str | None, dict[str, float], list[Any]]:
    """Language of the document, its shares, and the units with ``language`` set."""
    texts = [u.text for u in units]
    whole = detect_language(text)
    langs = unit_languages(texts, whole)
    shares = language_shares(texts, langs)
    document = next(iter(shares), None) or whole
    return (
        document,
        shares,
        [u.model_copy(update={"language": lang}) for u, lang in zip(units, langs, strict=True)],
    )
