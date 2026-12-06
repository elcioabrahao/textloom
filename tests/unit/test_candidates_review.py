"""M2: candidates (FR-CAN-01..06), review marks, Lakeloom submission (FR-OUT-03..05) and the
guide's submit/maintain stages, against an in-process fake Lakeloom with the tool contracts
read from Lakeloom's source (docs/backlog/m2-plan.md)."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, TextContent

from tests.conftest import SYNONYM_DOC, MakeSettings, iri
from textloom.candidates.aggregate import CorpusStats, aggregate
from textloom.candidates.model import Occurrence
from textloom.core import jobs, review
from textloom.core.services import Services
from textloom.errors import ForbiddenError
from textloom.pipeline.model import Evidence
from textloom.server.app import build_server

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_ ]{0,127}$")


class FakeLakeloom:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.status: dict[str, str] = {}
        self.server: MCPServer[Any] = MCPServer("fake-lakeloom")
        n = {"i": 0}

        def result(pid: str) -> CallToolResult:
            return CallToolResult(
                content=[TextContent(type="text", text=pid)],
                structured_content={"proposal_id": pid, "status": self.status[pid]},
            )

        def new(tool: str, args: dict[str, Any]) -> CallToolResult:
            self.calls.append((tool, args))
            n["i"] += 1
            pid = f"prop-{n['i']}"
            self.status[pid] = "draft"
            return result(pid)

        @self.server.tool(name="propose_add_concepts")
        def propose_add_concepts(
            model: str, terms: list[dict[str, Any]], note: str | None = None
        ) -> CallToolResult:
            for t in terms:  # Lakeloom's TermDraft name pattern
                assert _NAME.match(t["name"]), t
            return new("propose_add_concepts", {"model": model, "terms": terms, "note": note})

        @self.server.tool(name="propose_add_relation")
        def propose_add_relation(
            model: str, source: str, target: str, relation: str = "related", note: str | None = None
        ) -> CallToolResult:
            return new(
                "propose_add_relation",
                {"model": model, "source": source, "target": target, "relation": relation},
            )

        @self.server.tool(name="propose_change")
        def propose_change(proposal_id: str, operations: list[dict[str, Any]]) -> CallToolResult:
            self.calls.append(
                ("propose_change", {"proposal_id": proposal_id, "operations": operations})
            )
            return result(proposal_id)

        @self.server.tool(name="submit_proposal")
        def submit_proposal(proposal_id: str) -> CallToolResult:
            self.calls.append(("submit_proposal", {"proposal_id": proposal_id}))
            self.status[proposal_id] = "submitted"
            return result(proposal_id)

        @self.server.tool(name="get_proposal")
        def get_proposal(proposal_id: str) -> CallToolResult:
            return result(proposal_id)

        @self.server.tool(name="review_proposal")
        def review_proposal(proposal_id: str, decision: str) -> CallToolResult:
            raise AssertionError("Textloom must never review")

        _ = (
            propose_add_concepts,
            propose_add_relation,
            propose_change,
            submit_proposal,
            get_proposal,
            review_proposal,
        )

    def factory(self) -> Any:
        @asynccontextmanager
        async def connect() -> Any:
            async with Client(self.server) as c:
                yield c

        return connect


def _ev(i: int = 0) -> Evidence:
    return Evidence(
        document="file:///d.txt", sha256="0" * 64, page=1, start=i, end=i + 4, exact="text"
    )


def test_fr_can_01_c_value_and_singleton_rules() -> None:
    from tests.unit.test_pipeline_precise import _profile_and_shapes

    profile = _profile_and_shapes()[0]
    occ = [
        (
            "a",
            Occurrence(
                kind="term",
                label="dark wrapper",
                lemma="dark wrapper",
                parent=iri("Wrapper"),
                method="nlp_noun_phrase",
                score=0.4,
                evidence=_ev(),
            ),
        ),
        (
            "a",
            Occurrence(
                kind="term",
                label="leaf",
                lemma="leaf",
                method="nlp_noun_phrase",
                score=0.4,
                evidence=_ev(5),
            ),
        ),
        (
            "b",
            Occurrence(
                kind="term",
                label="leaves",
                lemma="leaf",
                method="nlp_noun_phrase",
                score=0.4,
                evidence=_ev(9),
            ),
        ),
    ]
    out = {c.label: c for c in aggregate(occ, CorpusStats(), profile)}
    assert "dark wrapper" in out  # a modifier on a known concept, with a parent
    assert out["dark wrapper"].parent == iri("Wrapper")
    assert "leaf" not in out  # a single common noun needs 3 occurrences


def test_fr_can_03_pmi_for_associations() -> None:
    from tests.unit.test_pipeline_precise import _profile_and_shapes

    profile = _profile_and_shapes()[0]
    a, b = iri("Corona"), iri("Robusto")
    occ = [
        (
            d,
            Occurrence(
                kind="related",
                label="",
                concept=a,
                other=b,
                method="nlp_relation",
                score=0.0,
                evidence=_ev(i),
            ),
        )
        for i, d in enumerate("xy")
    ]
    stats = CorpusStats(sentences_with_concepts=20, concept_sentences={a: 3, b: 2})
    [c] = aggregate(occ, stats, profile)
    assert c.kind == "related"
    assert c.score > 1.0
    stats_common = CorpusStats(sentences_with_concepts=4, concept_sentences={a: 4, b: 4})
    assert aggregate(occ, stats_common, profile) == []  # always together = no information


def test_lakeloom_names() -> None:
    assert review.lakeloom_name("dark wrapper") == "Dark wrapper"
    assert review.lakeloom_name("Connecticut-grown leaf") == "Connecticut grown leaf"
    assert review.lakeloom_name("1984 vintage") == "Vintage"
    assert review.lakeloom_name("§§") is None


@pytest.fixture
def m2(
    make_settings: MakeSettings, tmp_path: Path
) -> tuple[MCPServer[Any], Services, FakeLakeloom]:
    settings = make_settings(
        default_preset="precise",
        lakeloom={"default_model": "cigars", "mcp_url": "http://lakeloom.test/mcp"},
        exports=[{"name": "local", "uri": f"file://{tmp_path}/exports"}],
    )
    settings.model_cache = Path.home() / ".cache/textloom/models"
    services = Services.from_settings(settings)
    fake = FakeLakeloom()
    services.lakeloom_factory = fake.factory()
    return build_server(services), services, fake


async def call(client: Client, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    r = await client.call_tool(name, args or {})
    data = dict(r.structured_content or {})
    data["_is_error"] = bool(r.is_error)
    data["_text"] = "".join(getattr(c, "text", "") for c in r.content)
    return data


async def test_m2_exit_gate_flow_to_maintain(
    m2: tuple[MCPServer[Any], Services, FakeLakeloom], bucket: Path
) -> None:
    """Follow the guide: job -> candidates -> review -> drafts in Lakeloom -> submitted ->
    (human approves in Lakeloom) -> maintain. Textloom never reviews."""
    server, services, fake = m2
    (bucket / "06-shades.txt").write_text(SYNONYM_DOC, encoding="utf-8")
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice", "preset": "precise"},
        )
        first = await call(client, "start_extraction_job", {"workspace": "w"})
        await call(
            client,
            "start_extraction_job",
            {"workspace": "w", "confirm_token": first["confirm_token"]},
        )
        jobs.run_worker(services)
        g = await call(client, "get_next_steps", {"workspace": "w"})
        assert g["stage"] == "review"
        assert any(s["signal"] == "G7" and s["tool"] == "list_candidates" for s in g["steps"])

        cands = await call(client, "list_candidates", {"workspace": "w", "limit": 100})
        by_label = {c["label"]["untrusted_text"]: c for c in cands["candidates"]}
        assert "torpedo" in by_label  # FR-CAN-01 + FR-CAN-05: a defined new term
        assert by_label["torpedo"]["definitional_passages"]
        assert by_label["oscuro"]["kind"] == "synonym"  # FR-CAN-02 "(or Y)" pattern
        assert by_label["oscuro"]["concept"] == iri("Maduro")
        # "call a very dark wrapper a \"black cigar\"": a kind of wrapper, not a synonym.
        assert "black cigar" not in by_label
        assert "Maduro" not in by_label  # known labels are never candidates

        bad = await call(
            client,
            "mark_candidates",
            {
                "workspace": "w",
                "marks": [{"candidate": by_label["oscuro"]["key"], "mark": "rejected"}],
            },
        )
        assert bad["error"] == "validation_error"  # a rejection needs a reason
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
        g = await call(client, "get_next_steps", {"workspace": "w"})
        assert g["stage"] == "submit"
        assert not any(s["signal"] == "G5" for s in g["steps"])  # ask where results go first
        ask = next(s for s in g["steps"] if s["id"] == "G16-ask-delivery")
        assert ask["args"]["options"] == {"deliver_to": "lakeloom"}  # Lakeloom is configured
        await call(client, "update_workspace", ask["args"])
        g = await call(client, "get_next_steps", {"workspace": "w"})
        step = next(s for s in g["steps"] if s["signal"] == "G5")
        assert step["args"] == {"workspace": "w", "model": "cigars"}

        plan = await call(client, "submit_to_lakeloom", step["args"])
        assert plan["confirmed"] is False
        assert fake.calls == []  # the preview never writes to Lakeloom
        done = await call(
            client, "submit_to_lakeloom", {**step["args"], "confirm_token": plan["confirm_token"]}
        )
        assert not done["_is_error"], done
        tools_called = [t for t, _a in fake.calls]
        assert "propose_add_concepts" in tools_called
        assert "propose_change" in tools_called  # synonyms appended to the first draft
        concepts = next(a for t, a in fake.calls if t == "propose_add_concepts")
        assert "textloom: workspace=" in concepts["note"]  # FR-OUT-04 provenance
        assert "evidence=file://" in concepts["note"]
        assert all(not t.get("definition") for t in concepts["terms"])  # FR-CAN-05
        change = next(a for t, a in fake.calls if t == "propose_change")
        assert change["operations"][0]["op"] == "add_synonym"
        assert change["operations"][0]["concept_fqn"].startswith("cigars.")

        g = await call(client, "get_next_steps", {"workspace": "w"})
        assert any(s["id"] == "G6-submit-drafts" for s in g["steps"])
        # The user agrees to submit: Lakeloom's submit_proposal through Textloom.
        empty = await call(client, "submit_to_lakeloom", {"workspace": "w", "model": "cigars"})
        assert empty["error"] == "validation_error"  # nothing new to send
        for pid in list(fake.status):
            fake.status[pid] = "submitted"
        subs = await call(client, "get_submissions", {"workspace": "w", "refresh": True})
        assert {s["status"] for s in subs["submissions"]} == {"submitted"}
        g = await call(client, "get_next_steps", {"workspace": "w"})
        waiting = next(s for s in g["steps"] if s["id"] == "G6-waiting-review")
        assert waiting["actionable"] is False  # a Lakeloom reviewer acts, not the agent

        for pid in list(fake.status):  # a human reviewer approves in Lakeloom
            fake.status[pid] = "applied"
        await call(client, "get_submissions", {"workspace": "w", "refresh": True})
        g = await call(client, "get_next_steps", {"workspace": "w"})
        assert g["stage"] == "maintain"
        ready = {d["id"]: d["status"] for d in g["deliverables"]}
        assert ready["candidate-list"] == "ready"
        assert ready["review-summary"] == "ready"
        exp = await call(
            client,
            "export_results",
            {"workspace": "w", "destination": "local", "what": "candidates", "format": "csv"},
        )
        out = await call(
            client,
            "export_results",
            {
                "workspace": "w",
                "destination": "local",
                "what": "candidates",
                "format": "csv",
                "confirm_token": exp["confirm_token"],
            },
        )
        csv_text = Path(out["target"].removeprefix("file://")).read_text()
        assert csv_text.splitlines()[0].startswith("term,definition,synonyms")
    assert "review_proposal" not in [t for t, _a in fake.calls]


def test_nfr_sec_02_agents_cannot_mark(m2: tuple[MCPServer[Any], Services, FakeLakeloom]) -> None:
    _server, services, _fake = m2
    with pytest.raises(ForbiddenError):
        review.mark_candidates(services, "w", [], "agent", human=False)


async def test_submission_refuses_review_even_if_asked() -> None:
    from textloom.outputs.lakeloom_client import LakeloomSession

    fake = FakeLakeloom()
    async with fake.factory()() as client:
        with pytest.raises(ForbiddenError):
            await LakeloomSession(client, {}).call("review_proposal", {"proposal_id": "x"})


async def test_fr_agt_04_lakeloom_nested_errors_keep_their_code() -> None:
    """Lakeloom returns {"error": {"code", "message", "hint"}} (seen in the contract run)."""
    from textloom.errors import ValidationError
    from textloom.outputs.lakeloom_client import LakeloomSession

    class _Client:
        async def call_tool(self, name: str, args: dict[str, Any]) -> CallToolResult:
            return CallToolResult(
                content=[TextContent(type="text", text="Error `validation_error`: ...")],
                structured_content={
                    "error": {
                        "code": "validation_error",
                        "message": "description must not be null",
                        "hint": "check the operations",
                    }
                },
                is_error=True,
            )

    with pytest.raises(ValidationError) as err:
        await LakeloomSession(_Client(), {}).call("propose_add_concepts", {})
    assert err.value.details["lakeloom_error"] == "validation_error"
    assert "description must not be null" in err.value.message
    assert err.value.hint == "check the operations"
