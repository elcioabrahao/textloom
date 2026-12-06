"""M3 item 12 (ADR 0029): Textloom delivers value without Lakeloom.

The guide asks where results go (G16); facts are exported as CSV, Turtle and JSON-LD and the
report as Markdown to the built-in ``local`` destination; people decide on facts
(``mark_facts``); accepted vocabulary becomes an ontology patch (SKOS/Turtle) and local
synonyms, end to end, with no Lakeloom configured.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, SKOS

from tests.conftest import SYNONYM_DOC, MakeSettings, iri
from tests.unit.test_next_steps import DONE, job, ws
from textloom.candidates.model import Candidate
from textloom.config import GuideThresholds
from textloom.core import delivery, jobs
from textloom.core.next_steps import (
    ReviewState,
    deliverables,
    detect_g5,
    detect_g7_facts,
    detect_g16,
    detect_stage,
)
from textloom.core.services import Services
from textloom.errors import ForbiddenError
from textloom.ontology.profile import Profile
from textloom.outputs.patch import new_concept_iri, ontology_namespace, ontology_patch
from textloom.outputs.tables import FACT_HEADER, facts_csv, safe_cell
from textloom.pipeline.model import Evidence, Fact
from textloom.server.app import build_server

T = GuideThresholds()


def _ev(doc: str = "file:///d.txt") -> Evidence:
    return Evidence(document=doc, sha256="0" * 64, page=2, start=5, end=12, exact="=HYPERLINK")


# ---------------------------------------------------------------------- pure functions


def test_fr_out_08_csv_cells_never_run_as_formulas() -> None:
    assert safe_cell("=1+1") == "'=1+1"
    assert safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_cell("-3") == "'-3"
    assert safe_cell("Maduro") == "Maduro"
    assert safe_cell(-3) == -3  # numbers are values, not text
    fact = Fact(
        id="f_1",
        kind="object_property",
        subject="urn:x:entity/Cohiba",
        subject_label="Cohiba",
        predicate=iri("hasWrapper"),
        object=iri("Maduro"),
        object_label="Maduro",
        confidence=0.9,
        extractors=["lexical"],
        evidence=[_ev()],
        document="file:///d.txt",
    )
    rows = list(csv.reader(io.StringIO(facts_csv([fact], None, {"f_1": "accepted"}))))
    assert rows[0] == FACT_HEADER
    row = dict(zip(rows[0], rows[1], strict=True))
    assert row["review"] == "accepted"
    assert row["passage"] == "'=HYPERLINK"
    assert row["page"] == "2"
    assert row["predicate_label"] == "hasWrapper"  # no profile: the IRI's local name


def _profile(services: Services) -> Profile:
    from tests.unit.test_pipeline_precise import _profile_and_shapes

    _ = services
    return _profile_and_shapes()[0]


def test_fr_out_09_patch_uses_the_ontology_namespace_and_any_script(services: Services) -> None:
    profile = _profile(services)
    ns = ontology_namespace(profile, "urn:fallback/")
    assert iri("Maduro").startswith(ns)
    assert (
        new_concept_iri(ns, "  чорна   сигара ")
        == ns + "%D1%87%D0%BE%D1%80%D0%BD%D0%B0%20%D1%81%D0%B8%D0%B3%D0%B0%D1%80%D0%B0"
    )
    cands = [
        Candidate(
            key="c_term",
            kind="term",
            stage="vocabulary",
            label="torpedo",
            parent=iri("Cigar"),
            methods=["nlp_pattern"],
            support_documents=2,
            occurrences=3,
            confidence=0.8,
            evidence=[_ev("file:///a.txt")],
        ),
        Candidate(
            key="c_syn",
            kind="synonym",
            stage="thesaurus",
            label="black cigar",
            concept=iri("Maduro"),
            methods=["nlp_pattern"],
            support_documents=1,
            occurrences=1,
            confidence=0.7,
            evidence=[_ev("file:///b.txt")],
        ),
    ]
    g, counts = ontology_patch(
        cands,
        profile,
        workspace="ws_1",
        job_id="job_1",
        fallback_namespace="urn:fallback/",
        languages={"file:///a.txt": "en"},
    )
    assert counts == {"term": 1, "synonym": 1}
    term = URIRef(ns + "torpedo")
    assert (term, RDF.type, SKOS.Concept) in g
    assert (term, SKOS.prefLabel, Literal("torpedo", lang="en")) in g
    assert (term, SKOS.broader, URIRef(iri("Cigar"))) in g
    assert (URIRef(iri("Maduro")), SKOS.altLabel, Literal("black cigar")) in g
    notes = [str(o) for o in g.objects(term, SKOS.editorialNote)]
    assert notes
    assert "file:///a.txt" in notes[0]
    assert "c_term" in notes[0]
    assert not list(g.objects(term, SKOS.definition))  # FR-CAN-05: never a definition
    Graph().parse(data=g.serialize(format="turtle"), format="turtle")  # valid Turtle


# ---------------------------------------------------------------------- guide (pure)


def test_g16_asks_where_results_go() -> None:
    ask = detect_g16(ws(deliver_to=None), T)
    assert [s.id for s in ask] == ["G16-ask-delivery"]
    assert ask[0].tier == 3  # during setup
    assert ask[0].args["options"] == {"deliver_to": "local"}  # Lakeloom not configured
    assert "not configured" in ask[0].why
    with_lakeloom = detect_g16(ws(deliver_to=None, lakeloom_available=True), T)
    assert with_lakeloom[0].args["options"] == {"deliver_to": "lakeloom"}
    after_job = detect_g16(ws(**DONE, deliver_to=None, last_job=job(facts={"valid": 4})), T)
    assert after_job[0].tier == 2  # results exist: ask before review and delivery
    no_ontology = ws(
        deliver_to=None, ontology=ws().ontology.model_copy(update={"status": "failed"})
    )
    assert detect_g16(no_ontology, T) == []


def test_g16_export_facts_until_exported() -> None:
    w = ws(**DONE, last_job=job(facts={"valid": 4}))
    step = detect_g16(w, T)[0]
    assert step.id == "G16-export-facts"
    assert step.tool == "export_results"
    assert step.args["format"] == "csv"
    assert step.args["destination"] == "local"
    assert detect_g16(w.model_copy(update={"exported_jobs": ["job_1"]}), T) == []
    lake = detect_g16(w.model_copy(update={"deliver_to": "lakeloom"}), T)
    assert lake[0].id == "G16-export-facts"  # facts never go to Lakeloom
    assert detect_g16(ws(**DONE, last_job=job(facts={"rejected": 2})), T) == []


def test_g5_follows_the_users_choice() -> None:
    rv = ReviewState(candidates=3, accepted_unsubmitted=2, marks={"accepted": 2})
    base: dict[str, Any] = {**DONE, "last_job": job(), "review": rv}
    assert detect_g5(ws(**base, deliver_to=None), T) == []  # ask first (G16)
    local = detect_g5(ws(**base), T)[0]
    assert (local.id, local.tool) == ("G5-deliver-locally", "deliver_candidates_locally")
    missing = detect_g5(ws(**base, deliver_to="lakeloom"), T)[0]
    assert missing.id == "G5-lakeloom-missing"
    assert missing.args["options"] == {"deliver_to": "local"}
    lake = detect_g5(ws(**base, deliver_to="lakeloom", lakeloom_available=True), T)[0]
    assert lake.tool == "submit_to_lakeloom"


def test_fr_val_04_decided_facts_leave_the_review_stage() -> None:
    flagged = job(facts={"valid": 3, "needs_review": 2})
    pending = ws(**DONE, last_job=flagged, review=ReviewState(facts_pending=2))
    assert detect_stage(pending) == "review"
    assert detect_g7_facts(pending, T)[0].reach == 2
    decided = ws(**DONE, last_job=flagged, review=ReviewState(facts_pending=0))
    assert detect_stage(decided) == "maintain"
    assert detect_g7_facts(decided, T) == []


def test_fr_gde_07_deliverables_without_lakeloom() -> None:
    rv = ReviewState(candidates=3, accepted_unsubmitted=0, marks={"accepted": 2})
    d = {x.id: x for x in deliverables(ws(**DONE, last_job=job(), review=rv))}
    assert d["job-report"].status == "ready"
    assert d["ontology-patch"].status == "ready"  # stays ready after delivery
    assert d["ontology-patch"].tool == "deliver_candidates_locally"
    assert "Lakeloom" not in d["candidate-list"].title


# ---------------------------------------------------------------------- end to end


@pytest.fixture
def standalone(make_settings: MakeSettings) -> tuple[MCPServer[Any], Services]:
    """No Lakeloom and no export destination in the configuration file."""
    settings = make_settings(default_preset="precise")
    settings.model_cache = Path.home() / ".cache/textloom/models"
    assert not settings.lakeloom_configured
    services = Services.from_settings(settings)
    return build_server(services), services


async def call(client: Client, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    r = await client.call_tool(name, args or {})
    data = dict(r.structured_content or {})
    data["_is_error"] = bool(r.is_error)
    data["_text"] = "".join(getattr(c, "text", "") for c in r.content)
    return data


async def confirmed(client: Client, name: str, args: dict[str, Any]) -> dict[str, Any]:
    first = await call(client, name, args)
    assert first.get("confirmed") is False, first
    done = await call(client, name, {**args, "confirm_token": first["confirm_token"]})
    assert not done["_is_error"], done
    return done


async def test_adr_0029_results_without_lakeloom(
    standalone: tuple[MCPServer[Any], Services], bucket: Path
) -> None:
    """Follow the guide with no Lakeloom: ask where results go, export facts in standard
    formats, decide on a fact, deliver accepted vocabulary as a patch and local synonyms."""
    server, services = standalone
    (bucket / "06-shades.txt").write_text(SYNONYM_DOC, encoding="utf-8")
    async with Client(server) as client:
        info = await call(client, "get_server_info")
        assert info["providers"]["lakeloom"] is False
        assert [d["name"] for d in info["export_destinations"]] == ["local"]

        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice", "preset": "precise"},
        )
        await confirmed(client, "start_extraction_job", {"workspace": "w"})
        jobs.run_worker(services)

        g = await call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        ask = next(s for s in g["steps"] if s["id"] == "G16-ask-delivery")
        assert ask["args"]["options"] == {"deliver_to": "local"}
        assert not any(s["signal"] == "G5" for s in g["steps"])
        await call(client, "update_workspace", ask["args"])

        # Facts in standard formats, to the built-in local destination.
        g = await call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        step = next(s for s in g["steps"] if s["id"] == "G16-export-facts")
        out = await confirmed(client, "export_results", step["args"])
        table = Path(out["target"].removeprefix("file://"))
        assert table.parent.parent == services.settings.export_dir.resolve()
        rows = list(csv.DictReader(table.open(encoding="utf-8")))
        assert rows
        assert rows[0]["passage"]
        assert rows[0]["document"].startswith("file://")
        assert all(r["status"] == "valid" for r in rows)
        g = await call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        assert not any(s["id"] == "G16-export-facts" for s in g["steps"])
        report = await confirmed(
            client,
            "export_results",
            {"workspace": "w", "what": "report", "format": "markdown"},
        )
        assert (
            Path(report["target"].removeprefix("file://"))
            .read_text()
            .startswith("# Extraction job")
        )
        bad = await call(client, "export_results", {"workspace": "w", "format": "xlsx"})
        assert bad["error"] == "validation_error"

        # A person rejects one fact: it leaves the exports.
        facts = await call(client, "list_facts", {"workspace": "w", "status": "valid"})
        fid = facts["facts"][0]["id"]
        no_reason = await call(
            client, "mark_facts", {"workspace": "w", "marks": [{"fact": fid, "mark": "rejected"}]}
        )
        assert no_reason["error"] == "validation_error"
        await call(
            client,
            "mark_facts",
            {"workspace": "w", "marks": [{"fact": fid, "mark": "rejected", "reason": "wrong"}]},
        )
        rejected = await call(client, "list_facts", {"workspace": "w", "status": "rejected"})
        mine = next(f for f in rejected["facts"] if f["id"] == fid)
        assert mine["review"] == "rejected"
        assert "wrong" in mine["violated_rule"]
        ttl = await confirmed(client, "export_results", {"workspace": "w", "format": "turtle"})
        graph = Graph().parse(ttl["target"].removeprefix("file://"), format="turtle")
        assert ttl["items"] == len(rows) - 1
        assert len(graph) > 0

        # Review vocabulary, then deliver it locally.
        cands = await call(client, "list_candidates", {"workspace": "w", "limit": 100})
        marks = [
            {"candidate": c["key"], "mark": "accepted"}
            for c in cands["candidates"]
            if c["kind"] in ("term", "synonym")
        ]
        marks += [
            {"candidate": c["key"], "mark": "rejected", "reason": "not in scope"}
            for c in cands["candidates"]
            if c["kind"] not in ("term", "synonym")
        ]
        await call(client, "mark_candidates", {"workspace": "w", "marks": marks})
        g = await call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        step = next(s for s in g["steps"] if s["signal"] == "G5")
        assert step["id"] == "G5-deliver-locally"
        done = await confirmed(client, "deliver_candidates_locally", step["args"])
        patch = Graph().parse(done["target"].removeprefix("file://"), format="turtle")
        labels = {str(o) for o in patch.objects(None, SKOS.prefLabel)}
        assert "torpedo" in labels
        alt = {str(o): (s, o) for s, o in patch.subject_objects(SKOS.altLabel)}
        concept, label = alt["oscuro"]
        assert isinstance(label, Literal)
        assert label.language == "en"
        assert done["synonyms_applied"] >= 1

        status = await call(client, "get_workspace", {"workspace": "w"})
        local_syn = status["overrides"]["local_synonyms"]
        assert concept == URIRef(iri("Maduro"))
        assert "oscuro" in local_syn[str(concept)]
        subs = await call(client, "get_submissions", {"workspace": "w", "refresh": True})
        assert [(s["model"], s["status"]) for s in subs["submissions"]] == [("local", "applied")]
        again = await call(client, "deliver_candidates_locally", {"workspace": "w"})
        assert again["error"] == "validation_error"  # nothing left to deliver
        g = await call(client, "get_next_steps", {"workspace": "w", "limit": 10})
        assert not any(s["signal"] == "G5" for s in g["steps"])
        # The synonyms changed the profile: the guide asks for a new preview.
        assert g["stage"] == "calibrate"


def test_fr_val_04_agents_cannot_decide_on_facts(services: Services) -> None:
    with pytest.raises(ForbiddenError):
        delivery.mark_facts(services, "w", [], "agent", human=False)
