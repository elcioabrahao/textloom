# ruff: noqa: RUF001  (texts in Cyrillic and CJK on purpose)
"""Multilingual extraction (FR-EXT-11, FR-ONT-06, FR-DOC-04, FR-GDE-*; ADR 0028).

Short texts written for these tests, in several languages and scripts; no benchmark text.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from textloom.config import GuideThresholds
from textloom.core.next_steps import (
    CorpusState,
    LanguageState,
    OntologyState,
    WorkspaceState,
    detect_g15,
    detect_run,
)
from textloom.core.services import Services
from textloom.ontology.compiler import compile_profile
from textloom.ontology.labels import concept_name, patterns_for, property_name, property_names
from textloom.ontology.loaders import OntologyBundle
from textloom.server.app import build_server
from textloom.stages import language as lang_id
from textloom.stages.parse_text import parse_text
from textloom.stages.values import find_values

EN = (
    "The cigar was rolled by hand in Havana from tobacco grown in the Vuelta Abajo region, "
    "and it was aged for eighteen months before it was sold."
)
DE = (
    "Die Zigarre wurde in Havanna von Hand gerollt, aus Tabak aus der Region Vuelta Abajo, "
    "und sie reifte achtzehn Monate, bevor sie verkauft wurde."
)
RU = (
    "Сигару скрутили вручную в Гаване из табака, выращенного в регионе Вуэльта-Абахо, и она "
    "выдерживалась восемнадцать месяцев перед продажей."
)
ZH = (
    "这支雪茄在哈瓦那手工卷制，烟叶产自比那尔德里奥省的"
    "乌埃尔塔阿巴霍地区，并在出售前陈化了十八个月。"
)
AR = (
    "لُفّ هذا السيجار يدويًا في هافانا من تبغ زُرع "
    "في منطقة فويلتا أباخو، وعُتّق ثمانية عشر شهرًا قبل بيعه."
)
HI = (
    "यह सिगार हवाना में हाथ से लपेटा गया था, इसका तंबाकू वुएल्टा अबाजो क्षेत्र में उगाया गया था "
    "और इसे बेचने से पहले अठारह महीने तक रखा गया।"
)
UK = (
    "Сигару скрутили вручну в Гавані з тютюну, вирощеного в регіоні Вуельта-Абахо, і вона "
    "витримувалася вісімнадцять місяців перед продажем."
)

TTL = """
@prefix ex: <https://example.org/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
ex:Cigar a owl:Class ; skos:prefLabel "cigar"@en, "Zigarre"@de, "сигара"@ru .
ex:Region a owl:Class ; skos:prefLabel "region"@en .
ex:origin a owl:ObjectProperty ; rdfs:label "origin"@en, "Herkunft"@de ;
    skos:altLabel "comes from"@en, "stammt aus"@de ;
    rdfs:domain ex:Cigar ; rdfs:range ex:Region .
"""


def _profile() -> Any:
    bundle = OntologyBundle(
        source_name="t",
        kind="file",
        locator="t",
        release=None,
        ontology_bytes=TTL.encode(),
        ontology_format="turtle",
    )
    return compile_profile(bundle)


@pytest.mark.parametrize(
    ("text", "code"),
    [(EN, "en"), (DE, "de"), (RU, "ru"), (ZH, "zh"), (AR, "ar"), (HI, "hi"), (UK, "uk")],
)
def test_fr_doc_04_language_is_identified_in_many_scripts(text: str, code: str) -> None:
    assert lang_id.detect_language(text) == code


def test_fr_doc_04_short_text_is_not_guessed() -> None:
    assert lang_id.detect_language("Cohiba 1966") is None


def test_fr_doc_04_each_unit_gets_its_language_and_short_units_inherit() -> None:
    text = f"Summary\n\n{EN}\n\n{DE}\n\nAnhang\n\n{RU}"
    doc = parse_text(text.encode(), uri="mem://x.txt", sha256="0", media_type="text/plain")
    langs = [u.language for u in doc.units]
    assert langs == ["en", "en", "de", "de", "ru"]  # headings take a neighbour's language
    assert set(doc.languages) == {"en", "de", "ru"}
    assert doc.language == max(doc.languages, key=lambda k: doc.languages[k])


def test_fr_ont_06_labels_are_chosen_by_the_text_language() -> None:
    p = _profile()
    cigar = next(c for c in p.body.concepts if c.iri.endswith("Cigar"))
    region = next(c for c in p.body.concepts if c.iri.endswith("Region"))
    assert {x.text for x in patterns_for(cigar, "de")} >= {"Zigarre"}
    assert "cigar" not in {x.text for x in patterns_for(cigar, "de")}
    # No label in Ukrainian: every label stays usable.
    assert {x.text for x in patterns_for(cigar, "uk")} >= {"cigar", "Zigarre", "сигара"}
    assert concept_name(cigar, "de") == "Zigarre"
    assert concept_name(region, "de") == "region"  # English preferred label as fallback
    origin = p.body.relations[0]
    assert property_name(origin, "de") == "Herkunft"
    assert property_names(origin, "de") == ["Herkunft", "stammt aus"]
    assert property_names(origin, "fr") == ["origin"]


@pytest.mark.parametrize(
    ("text", "code", "iso"),
    [
        ("Gegründet am 3. März 1999.", "de", "1999-03-03"),
        ("Основан 12 октября 1999 года.", "ru", "1999-10-12"),
        ("Заснований 5 березня 2001 року.", "uk", "2001-03-05"),
        ("成立于1999年10月1日。", "zh", "1999-10-01"),
        ("Fondée le 14 juillet 1789.", "fr", "1789-07-14"),
    ],
)
def test_fr_ext_05_dates_in_languages_without_a_pack(text: str, code: str, iso: str) -> None:
    assert [v.value for v in find_values(text, 0, 0, code) if v.kind == "date"] == [iso]


def test_fr_ext_11_scripts_without_spaces_are_tokenised_by_character() -> None:
    from textloom.languages.base import blank_pipeline

    nlp = blank_pipeline("ja")
    assert [t.text for t in nlp("東京は首都")] == ["東", "京", "は", "首", "都"]


# ------------------------------------------------------------------------------ guide (G15)

T = GuideThresholds()


def _ws(**languages: Any) -> WorkspaceState:
    return WorkspaceState(
        id="ws_1",
        name="w",
        preset="balanced",
        pipeline_hash="P",
        corpus=CorpusState(id="c", name="docs", documents={"registered": 4, "parsed": 6}),
        ontology=OntologyState(source="s", kind="file", status="ok", profile_hash="H"),
        languages=LanguageState(**languages),
    )


def test_fr_gde_g15_asks_about_languages_until_answered() -> None:
    steps = detect_g15(_ws(), T)
    ask = next(s for s in steps if s.id == "G15-ask-languages")
    assert ask.tool == "update_workspace"
    assert ask.args["options"] == {"multilingual": True, "detect_languages_first": True}
    assert not [s for s in detect_g15(_ws(multilingual=False), T) if s.id == "G15-ask-languages"]


def test_fr_gde_g15_survey_comes_before_the_run_when_asked() -> None:
    ws = _ws(multilingual=True, detect_languages_first=True, undetected_documents=4)
    assert [s.id for s in detect_g15(ws, T)] == ["G15-survey"]
    assert detect_run(ws, T) == []  # no full run before the languages are known
    running = _ws(multilingual=True, detect_languages_first=True, survey_job="job_1")
    assert [s.id for s in detect_g15(running, T)] == ["G15-survey-running"]
    done = _ws(multilingual=True, detect_languages_first=True, undetected_documents=0)
    assert detect_g15(done, T) == []


def test_fr_gde_g15_points_at_missing_labels_and_fallback_languages() -> None:
    ws = _ws(
        multilingual=True,
        documents_by_language={"en": 5, "de": 4, "uk": 1},
        label_coverage={"en": 1.0, "de": 0.2, "uk": 0.0},
        fallback_languages=["de", "uk"],
    )
    steps = {s.id: s for s in detect_g15(ws, T)}
    assert steps["G15-labels"].evidence["documents"] == {"de": 4, "uk": 1}
    assert steps["G15-fallback"].who == "operator"
    assert not steps["G15-fallback"].actionable


# ------------------------------------------------------------------------ tools end to end


@pytest.fixture
def server(services: Services) -> MCPServer[Any]:
    return build_server(services)


async def _call(client: Client, name: str, args: dict[str, Any]) -> dict[str, Any]:
    r = await client.call_tool(name, args)
    assert r.structured_content is not None
    return {**dict(r.structured_content), "_is_error": bool(r.is_error)}


async def test_fr_ws_options_are_validated_and_change_the_pipeline_hash(
    server: MCPServer[Any], services: Services, bucket: Path
) -> None:
    from textloom.core.jobs import pipeline_spec
    from textloom.core.workspaces import get_workspace_row

    async with Client(server) as client:
        await _call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await _call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice"},
        )
        with services.db.session() as s:
            before = get_workspace_row(s, "w").pipeline_hash
        bad = await _call(client, "update_workspace", {"workspace": "w", "options": {"x": 1}})
        assert bad["error"] == "validation_error"
        bad = await _call(
            client, "update_workspace", {"workspace": "w", "options": {"domain_range": "loose"}}
        )
        assert bad["error"] == "validation_error"
        r = await _call(
            client,
            "update_workspace",
            {"workspace": "w", "options": {"domain_range": "soft", "multilingual": True}},
        )
        assert not r["_is_error"]
        with services.db.session() as s:
            ws = get_workspace_row(s, "w")
            assert ws.pipeline_hash != before
            assert pipeline_spec(services, ws)["options"]["domain_range"] == "soft"
        # Answering the language question alone does not change the pipeline.
        await _call(
            client, "update_workspace", {"workspace": "w", "options": {"domain_range": None}}
        )
        with services.db.session() as s:
            assert get_workspace_row(s, "w").pipeline_hash == before


async def test_fr_doc_04_survey_records_document_languages(
    server: MCPServer[Any], services: Services, bucket: Path
) -> None:
    from textloom.core import jobs

    (bucket / "10-de.txt").write_text(DE + "\n\n" + DE, encoding="utf-8")
    (bucket / "11-mixed.txt").write_text(f"{EN}\n\n{RU}\n\n{RU}", encoding="utf-8")
    async with Client(server) as client:
        await _call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await _call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice"},
        )
        await _call(
            client,
            "update_workspace",
            {"workspace": "w", "options": {"multilingual": True, "detect_languages_first": True}},
        )
        g = await _call(client, "get_next_steps", {"workspace": "w"})
        assert g["steps"][0]["id"] == "G15-survey"
        first = await _call(client, "survey_languages", {"workspace": "w"})
        assert first["confirmed"] is False
        assert first["preview"]["models"] == []
        started = await _call(
            client,
            "survey_languages",
            {"workspace": "w", "confirm_token": first["confirm_token"]},
        )
        jobs.run_worker(services)
        job = await _call(client, "get_job", {"job": started["job"]})
        langs = job["report"]["languages"]
        assert langs["documents_by_language"]["de"] == 1
        assert langs["documents_by_language"]["en"] >= 5
        assert langs["mixed_documents_count"] == 1
        assert "de" in langs["fallback_languages"]
        g = await _call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        ids = [s["id"] for s in g["steps"]]
        assert "G15-survey" not in ids
        assert "G15-fallback" in ids
        assert "G15-labels" in ids  # the cigar fixture has English labels only
        # The survey is not an extraction: the guide still proposes the first run.
        assert g["stage"] == "calibrate"


def test_fr_ext_11_gliner_words_keep_marks_and_split_scripts_without_spaces() -> None:
    from textloom.stages.gliner_words import ScriptAwareSplitter

    def words(text: str) -> list[str]:
        return [w for w, _, _ in ScriptAwareSplitter()(text)]

    assert words("पर्वत श्रृंखला") == ["पर्वत", "श्रृंखला"]  # vowel signs stay in the word
    assert words("黄山是山脉") == ["黄", "山", "是", "山", "脉"]
    # Latin text splits exactly as GLiNER's own splitter did.
    assert words("The co-founder of Nikon_D1, 1999.") == [
        "The",
        "co-founder",
        "of",
        "Nikon_D1",
        ",",
        "1999",
        ".",
    ]


def test_fr_ont_06_relation_cues_follow_the_profile_and_the_text_language() -> None:
    from types import SimpleNamespace

    from textloom.pipeline.runtime import ModelLoader
    from textloom.stages.relations import RelationsStage

    stage = RelationsStage(loader=cast(ModelLoader, None), options={})
    with_de = _profile()
    english_only = compile_profile(
        OntologyBundle(
            source_name="t2",
            kind="file",
            locator="t2",
            release=None,
            ontology_bytes=TTL.replace(', "Herkunft"@de', "")
            .replace(', "stammt aus"@de', "")
            .encode(),
            ontology_format="turtle",
        )
    )
    # The same stage serves several profiles (benchmarks, workers): cues must not leak.
    for profile, expected in ((english_only, {"origin"}), (with_de, {"herkunft", "stammt"})):
        ctx = cast(Any, SimpleNamespace(profile=profile))
        cues, _suffixes, chars = stage._cues(ctx, profile.body.relations[0], "de")  # pyright: ignore[reportPrivateUsage]
        assert set(cues) == expected
        assert not chars
