"""Word splitting for GLiNER in every script (ADR 0028).

GLiNER splits text into words with ``\\w+(?:[-_]\\w+)*|\\S`` before its transformer sees it, and
predicts spans on those words. Two scripts families break that:

- **combining marks** (Devanagari, Bengali, Tamil, Thai, Arabic diacritics...) are not ``\\w``
  in Python, so "पर्वत" became "पर", "्", "वत": no Hindi entity could be found;
- **scripts written without spaces** (Chinese, Japanese, Thai, Lao, Khmer, Myanmar, Tibetan)
  made a whole clause one "word", so no entity shorter than it could be found.

The replacement keeps combining marks inside words and makes each character of those scripts
its own word (GLiNER then predicts multi-character spans over them).
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections.abc import Iterator
from functools import cache
from typing import Any

#: Scripts written without spaces between words: one GLiNER word per character.
_NO_SPACE_RANGES = (
    "฀-๿"  # Thai
    "຀-໿"  # Lao
    "ༀ-࿿"  # Tibetan
    "က-႟"  # Myanmar
    "ក-៿"  # Khmer
    "぀-ヿ"  # Hiragana, Katakana
    "㐀-䶿"  # CJK extension A
    "一-鿿"  # CJK unified ideographs
    "豈-﫿"  # CJK compatibility ideographs
)


def _ranges(codepoints: list[int]) -> str:
    out: list[str] = []
    start = prev = codepoints[0]
    for cp in codepoints[1:]:
        if cp == prev + 1:
            prev = cp
            continue
        out.append(_span(start, prev))
        start = prev = cp
    out.append(_span(start, prev))
    return "".join(out)


def _span(a: int, b: int) -> str:
    return re.escape(chr(a)) if a == b else f"{re.escape(chr(a))}-{re.escape(chr(b))}"


@cache
def word_pattern() -> re.Pattern[str]:
    marks = [
        cp
        for cp in range(sys.maxunicode + 1)
        if unicodedata.category(chr(cp)) in ("Mn", "Mc", "Me")
    ]
    m = _ranges(marks)
    word = rf"(?:[^\W{_NO_SPACE_RANGES}]|[{m}])+"
    return re.compile(rf"[{_NO_SPACE_RANGES}][{m}]*|{word}(?:[-_]{word})*|\S")


class ScriptAwareSplitter:
    """Drop-in for ``gliner``'s ``WhitespaceTokenSplitter``: yields (word, start, end)."""

    def __call__(self, text: str) -> Iterator[tuple[str, int, int]]:
        for match in word_pattern().finditer(text):
            yield match.group(), match.start(), match.end()


def install(model: Any) -> Any:
    """Replace a loaded GLiNER model's word splitter when it is the whitespace one."""
    processor = getattr(model, "data_processor", None)
    splitter = getattr(processor, "words_splitter", None)
    inner = getattr(splitter, "splitter", None)  # gliner's WordsSplitter wraps the backend
    if processor is not None and type(splitter).__name__ == "WhitespaceTokenSplitter":
        processor.words_splitter = ScriptAwareSplitter()
    elif splitter is not None and type(inner).__name__ == "WhitespaceTokenSplitter":
        splitter.splitter = ScriptAwareSplitter()
    return model
