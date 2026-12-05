"""FR-EXT-11 language packs (ADR 0014, ADR 0017)."""

from __future__ import annotations

import hashlib
import importlib
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import textloom.languages as languages
from textloom.config import LicencePolicy
from textloom.core.jobs import build_report
from textloom.errors import NotFoundError
from textloom.languages import ENGLISH, LanguagePack, get_pack, register_pack, unregister_pack
from textloom.models_registry import get_model, registry_report
from textloom.ontology.compiler import _variants  # pyright: ignore[reportPrivateUsage]
from textloom.pipeline.model import trim_span
from textloom.pipeline.runtime import ModelLoader, Pipeline
from textloom.stages.language import detect_language
from textloom.stages.linking import normalise_surface
from textloom.stages.parse_text import parse_text
from textloom.stages.values import find_values

PT_PACK_SRC = Path(__file__).parents[2] / "packs" / "textloom-lang-pt" / "src"
PT_TEXT = (
    "O charuto é feito com folhas de tabaco que são envelhecidas por meses. "
    "A capa do charuto também é importante para o sabor e para a aparência."
)


@pytest.fixture
def pt_module() -> Iterator[ModuleType]:
    sys.path.insert(0, str(PT_PACK_SRC))
    try:
        yield importlib.import_module("textloom_lang_pt")
    finally:
        sys.path.remove(str(PT_PACK_SRC))
        unregister_pack("pt")


def test_fr_ext_11_english_is_builtin_and_the_default() -> None:
    assert get_pack("en") is ENGLISH
    assert get_pack(None) is ENGLISH
    assert get_pack("en-GB") is ENGLISH
    assert not ENGLISH.fallback
    assert "en" in languages.installed_packs()


def test_fr_ext_11_language_without_pack_uses_neutral_fallback() -> None:
    pack = get_pack("de")
    assert pack.fallback
    assert pack.code == "de"
    assert pack.label_variants("Zigarre") == ["zigarre"]
    assert set(pack.all_units()) == set(languages.NEUTRAL_UNITS)
    assert not pack.candidate_patterns


def test_fr_ext_11_english_resources_live_in_the_pack() -> None:
    assert _variants("Wrapper Leaf", "en") == ["wrapper leaf", "wrapper leafs"]
    assert _variants("Humidor", None) == ["humidor", "humidors"]
    values = find_values("Aged 18 months, 5 inches long, on 12 March 2020.", 0, 0)
    assert [(v.value, v.unit) for v in values] == [
        (18.0, "months"),
        (5.0, "inches"),
        ("2020-03-12", None),
    ]
    assert normalise_surface("The  Robusto") == "robusto"


def test_fr_ext_11_portuguese_is_not_in_the_default_install() -> None:
    with pytest.raises(NotFoundError):
        get_model("spacy-pt-sm")
    assert trim_span("o charuto", 0, 9) == (0, 9)
    # Recognised (identification only) but processed in fallback mode.
    assert detect_language(PT_TEXT) == "pt"
    assert get_pack("pt").fallback
    assert [v.unit for v in find_values("18 meses", 0, 0, "pt")] == [None]


def test_fr_ext_11_registered_pack_supplies_resources_and_models(
    pt_module: ModuleType,
) -> None:
    pack: LanguagePack = pt_module.PACK
    register_pack(pack)
    assert get_pack("pt") is pack
    assert not pack.fallback
    assert detect_language(PT_TEXT) == "pt"
    assert [(v.value, v.unit) for v in find_values("18 meses", 0, 0, "pt")] == [(18.0, "meses")]
    assert normalise_surface("o charuto") == "charuto"
    assert trim_span("o charuto", 0, 9) == (2, 9)
    entry = get_model("spacy-pt-sm")
    assert entry.licence == "CC-BY-SA-4.0"
    report = {r["key"]: r for r in registry_report(LicencePolicy())}
    assert report["spacy-pt-sm"]["allowed"] is False  # licence policy still applies
    unregister_pack("pt")
    with pytest.raises(NotFoundError):
        get_model("spacy-pt-sm")


class _EP:
    def __init__(self, name: str, obj: Any) -> None:
        self.name = name
        self._obj = obj

    def load(self) -> Any:
        if isinstance(self._obj, Exception):
            raise self._obj
        return self._obj


def test_fr_ext_11_packs_are_discovered_through_the_entry_point(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fr = LanguagePack(code="fr", name="French", articles=("le", "la", "les"))
    eps = [
        _EP("broken", ImportError("missing dependency")),
        _EP("fr", lambda: fr),
        _EP("junk", object()),
    ]
    monkeypatch.setattr(languages, "entry_points", lambda group: eps)  # pyright: ignore[reportUnknownLambdaType]
    languages._discovered.cache_clear()  # pyright: ignore[reportPrivateUsage]
    languages._clear_caches()  # pyright: ignore[reportPrivateUsage]
    try:
        packs = languages.installed_packs()
        assert sorted(packs) == ["en", "fr"]  # broken and junk plugins are skipped
        assert normalise_surface("la Cohiba") == "cohiba"
    finally:
        monkeypatch.undo()
        languages._discovered.cache_clear()  # pyright: ignore[reportPrivateUsage]
        languages._clear_caches()  # pyright: ignore[reportPrivateUsage]
    assert "fr" not in languages.installed_packs()


def test_fr_ext_11_fallback_documents_are_reported(tmp_path: Path) -> None:
    from tests.unit.test_pipeline_precise import NS, _profile_and_shapes  # pyright: ignore[reportPrivateUsage]

    loader = ModelLoader(LicencePolicy(), tmp_path)
    pipe = Pipeline.build(["linguistic", "candidates"], {}, loader)
    data = PT_TEXT.encode()
    doc = parse_text(
        data,
        uri="file:///pt.txt",
        sha256=hashlib.sha256(data).hexdigest(),
        media_type="text/plain",
    )
    assert doc.language == "pt"
    profile, _ = _profile_and_shapes()
    ctx = pipe.run(doc, profile, NS)
    assert ctx.stats["language_mode"] == "fallback"
    assert any("fallback" in n for n in ctx.notes)
    assert len(ctx.sentences) == 2  # tokens and sentences still work

    class _Item:
        def __init__(self, uri: str, mode: str) -> None:
            self.uri, self.state, self.facts, self.error = uri, "done", 1, None
            self.stats = {"language_mode": mode}

    class _Job:
        preset = "precise"

    report = build_report(
        [_Item("file:///pt.txt", "fallback"), _Item("file:///en.txt", "pack")],  # type: ignore[list-item]
        [],
        _Job(),  # type: ignore[arg-type]
    )
    assert report["documents_in_language_fallback"] == ["file:///pt.txt"]
