"""Light language detection by stop-word counts (FR-DOC-04, Q-5: English and Portuguese).

Deliberately small and dependency-free; it only needs to pick label languages and models.
Returns ``None`` when the evidence is too thin.
"""

from __future__ import annotations

import re

_STOPWORDS: dict[str, frozenset[str]] = {
    "en": frozenset(
        [
            "the",
            "and",
            "of",
            "to",
            "in",
            "is",
            "a",
            "that",
            "it",
            "for",
            "with",
            "as",
            "was",
            "on",
            "are",
            "be",
            "by",
            "this",
            "from",
            "or",
            "an",
            "which",
            "its",
            "at",
            "not",
            "have",
            "has",
            "but",
            "they",
            "their",
        ]
    ),
    "pt": frozenset(
        [
            "o",
            "a",
            "os",
            "as",
            "de",
            "do",
            "da",
            "dos",
            "das",
            "e",
            "que",
            "em",
            "um",
            "uma",
            "para",
            "com",
            "não",
            "por",
            "se",
            "na",
            "no",
            "mais",
            "como",
            "é",
            "são",
            "ao",
            "pelo",
            "pela",
            "também",
        ]
    ),
    "es": frozenset(
        [
            "el",
            "la",
            "los",
            "las",
            "de",
            "del",
            "y",
            "que",
            "en",
            "un",
            "una",
            "para",
            "con",
            "no",
            "por",
            "se",
            "es",
            "son",
            "al",
            "lo",
            "como",
            "más",
            "pero",
            "sus",
        ]
    ),
}
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect_language(text: str, min_hits: int = 3) -> str | None:
    words = [w.lower() for w in _WORD.findall(text[:20000])]
    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOPWORDS.items()}
    lang, best = max(sorted(scores.items()), key=lambda kv: kv[1])
    if best < min_hits:
        return None
    if sum(1 for s in scores.values() if s == best) > 1:
        return None
    return lang
