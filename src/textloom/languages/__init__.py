"""Language packs (FR-EXT-11, ADR 0014, ADR 0017).

Packs are discovered through the ``textloom.languages`` entry point; the value is a
:class:`LanguagePack` instance or a zero-argument callable returning one. English is built
in and always present. A language without a pack gets :func:`fallback_pack`.
"""

from __future__ import annotations

import logging
import re
from functools import cache
from importlib.metadata import entry_points

from textloom.languages.base import NEUTRAL_UNITS, LanguagePack, blank_pipeline, fallback_pack
from textloom.languages.english import ENGLISH

__all__ = [
    "ENGLISH",
    "NEUTRAL_UNITS",
    "LanguagePack",
    "all_articles",
    "all_units",
    "articles_pattern",
    "blank_pipeline",
    "fallback_pack",
    "get_pack",
    "installed_packs",
    "register_pack",
    "unregister_pack",
]

ENTRY_POINT = "textloom.languages"
DEFAULT_LANGUAGE = "en"
_log = logging.getLogger(__name__)
_registered: dict[str, LanguagePack] = {}


@cache
def _discovered() -> dict[str, LanguagePack]:
    out: dict[str, LanguagePack] = {ENGLISH.code: ENGLISH}
    for ep in sorted(entry_points(group=ENTRY_POINT), key=lambda e: e.name):
        try:
            obj = ep.load()
            pack = obj() if callable(obj) and not isinstance(obj, LanguagePack) else obj
        except Exception:  # a broken plugin must not stop the server
            _log.exception("language pack %r failed to load", ep.name)
            continue
        if not isinstance(pack, LanguagePack):
            _log.error("entry point %r is not a LanguagePack; ignored", ep.name)
            continue
        out.setdefault(pack.code, pack)
    return out


def installed_packs() -> dict[str, LanguagePack]:
    """Packs by language code: built-in, then entry points, then ``register_pack``."""
    return {**_discovered(), **_registered}


def register_pack(pack: LanguagePack) -> None:
    """Install a pack at runtime (embedding applications and tests)."""
    _registered[pack.code] = pack
    _clear_caches()


def unregister_pack(code: str) -> None:
    _registered.pop(code, None)
    _clear_caches()


def _clear_caches() -> None:
    all_articles.cache_clear()
    articles_pattern.cache_clear()
    all_units.cache_clear()


def get_pack(code: str | None) -> LanguagePack:
    """The pack for a language; English when the language is unknown, the language-neutral
    fallback when it is known but has no pack."""
    code = (code or DEFAULT_LANGUAGE).split("-")[0].lower()
    return installed_packs().get(code) or fallback_pack(code)


@cache
def all_articles() -> tuple[str, ...]:
    """Leading articles of every installed pack (ontology labels carry no language)."""
    return tuple(sorted({a for p in installed_packs().values() for a in p.articles}))


@cache
def articles_pattern() -> re.Pattern[str]:
    words = "|".join(re.escape(a) for a in sorted(all_articles(), key=len, reverse=True))
    return re.compile(rf"^(?:{words})\s+" if words else r"(?!)", re.IGNORECASE)


@cache
def all_units() -> dict[str, tuple[str, float]]:
    """Unit surfaces of every installed pack, to convert a value whatever its language."""
    out = dict(NEUTRAL_UNITS)
    for p in installed_packs().values():
        out.update(p.units)
    return out
