"""Light language detection by stop-word counts (FR-DOC-04, FR-EXT-11).

Deliberately small and dependency-free; it only needs to pick label languages and a language
pack. Stop words come from the installed packs; a few lists below are kept for
*identification only*, so that a document in a language without a pack is recognised and
processed in fallback mode instead of being treated as English (ADR 0017). Returns ``None``
when the evidence is too thin.
"""

from __future__ import annotations

import re

from textloom.languages import installed_packs

# Identification only: recognising a language is not supporting it.
_IDENTIFY_ONLY: dict[str, frozenset[str]] = {
    "pt": frozenset(
        "o a os as de do da dos das e que em um uma para com não por se na no mais como é são "
        "ao pelo pela também".split()
    ),
    "es": frozenset(
        "el la los las de del y que en un una para con no por se es son al lo como más pero "
        "sus".split()
    ),
}
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def _stopwords() -> dict[str, frozenset[str]]:
    out = dict(_IDENTIFY_ONLY)
    for code, pack in installed_packs().items():
        if pack.stopwords:
            out[code] = pack.stopwords
    return out


def detect_language(text: str, min_hits: int = 3) -> str | None:
    words = [w.lower() for w in _WORD.findall(text[:20000])]
    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _stopwords().items()}
    lang, best = max(sorted(scores.items()), key=lambda kv: kv[1])
    if best < min_hits:
        return None
    if sum(1 for s in scores.values() if s == best) > 1:
        return None
    return lang
