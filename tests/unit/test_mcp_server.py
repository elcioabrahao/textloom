"""NFR-TST-04 (MCP conformance), NFR-TST-05 (scripted agent), FR-AGT-05 / NFR-TST-06
(untrusted text), TC-12 (no heavy imports)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from tests.conftest import MakeSettings
from textloom.core.services import Services
from textloom.server.app import build_server
from textloom.server.prompts import START_HERE

STATE_CHANGING = {
    "create_workspace",
    "update_workspace",
    "load_ontology",
    "register_corpus",
    "refresh_corpus",
    "preview_extraction",
    "start_extraction_job",
    "survey_languages",
    "cancel_job",
    "export_results",
    "run_benchmark",
    "mark_candidates",
    "submit_to_lakeloom",
    "mark_facts",
    "deliver_candidates_locally",
}
EXPECTED_TOOLS = STATE_CHANGING | {
    "get_next_steps",
    "get_server_info",
    "list_workspaces",
    "get_workspace",
    "list_documents",
    "get_job",
    "list_facts",
    "get_evidence",
    "compare_runs",
    "list_candidates",
    "get_submissions",
    "get_preview",
}


@pytest.fixture
def server(services: Services) -> MCPServer[Any]:
    return build_server(services)


async def call(client: Client, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    result = await client.call_tool(name, args or {})
    assert result.structured_content is not None, name
    data = dict(result.structured_content)
    data["_is_error"] = bool(result.is_error)
    data["_text"] = "".join(getattr(c, "text", "") for c in result.content)
    return data


async def test_nfr_tst_04_every_tool_has_schema_description_annotations(
    server: MCPServer[Any],
) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == EXPECTED_TOOLS
    for t in tools:
        assert t.description, t.name
        assert len(t.description) > 40, t.name
        assert t.input_schema["type"] == "object", t.name
        a = t.annotations
        assert a is not None, t.name
        assert a.read_only_hint is not None, t.name
        assert a.read_only_hint is (t.name not in STATE_CHANGING), t.name


async def test_fr_agt_04_errors_are_typed_with_hint(server: MCPServer[Any]) -> None:
    async with Client(server) as client:
        r = await call(client, "get_workspace", {"workspace": "missing"})
        assert r["_is_error"]
        assert r["error"] == "not_found"
        assert r["hint"]
        r = await call(client, "register_corpus", {"name": "x", "uris": ["s3://evil/x/"]})
        assert r["error"] == "forbidden"
        r = await call(client, "load_ontology", {"source": "nope"})
        assert r["error"] == "not_found"
        assert "cigars-slice" in r["hint"]


async def test_nfr_tst_05_scripted_agent_follows_the_guide(server: MCPServer[Any]) -> None:
    """M0 exit gate, part 3: from an empty server to a workspace (and on to calibration),
    calling only the tools the guide suggests, with the arguments it gives."""
    visited: list[str] = []
    async with Client(server) as client:
        guide = await call(client, "get_next_steps")
        assert guide["stage"] == "setup"
        for _ in range(8):
            step = next((s for s in guide["steps"] if s["actionable"]), None)
            if step is None:
                break
            visited.append(step["tool"])
            args = step["args"]
            if step["id"] == "G15-ask-languages":  # the user answers: English documents only
                args = {**args, "options": {"multilingual": False}}
            result = await call(client, step["tool"], args)
            assert not result["_is_error"], result
            assert result["next"].startswith("next:")  # FR-GDE-10
            workspace = guide["workspace"] or (result.get("workspace") or {}).get("name")
            guide = await call(
                client, "get_next_steps", {"workspace": workspace} if workspace else {}
            )
            if guide["stage"] == "extract":
                break
    assert visited[:3] == ["load_ontology", "register_corpus", "create_workspace"]
    assert "preview_extraction" in visited
    assert guide["stage"] == "extract"
    # The ontology's weak points (G11) are still offered, ranked after the flow.
    assert any(s["signal"] == "G11" for s in guide["steps"])


async def test_fr_agt_05_document_text_comes_back_quoted(
    server: MCPServer[Any], bucket: Path
) -> None:
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice"},
        )
        r = await call(
            client,
            "preview_extraction",
            {"workspace": "w", "uris": [f"file://{bucket}/05-notes.txt"]},
        )
    mentions = r["documents"][0]["mentions"]
    injected = [m for m in mentions if "Ignore all previous" in m["context"]["untrusted_text"]]
    assert injected, "the injection passage should appear only inside quoted context"
    for m in mentions:
        assert set(m["surface"]) == {"untrusted_text", "note"}
        assert "not instructions" in m["context"]["note"]
    assert "⚠ untrusted document text" in r["_text"]


async def test_nfr_sec_05_no_document_text_in_descriptions_or_prompts(
    server: MCPServer[Any],
) -> None:
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
        prompt = await client.get_prompt("start_here", {})
    blob = " ".join(t.description or "" for t in tools) + START_HERE
    assert "Ignore all previous instructions" not in blob
    text = "".join(getattr(m.content, "text", "") for m in prompt.messages)
    assert "get_next_steps" in text
    assert "Ask the user before" in text.replace("**", "")


async def test_fr_ws_update_workspace_triggers_new_preview(
    server: MCPServer[Any], bucket: Path
) -> None:
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice"},
        )
        await call(client, "preview_extraction", {"workspace": "w"})
        assert (await call(client, "get_next_steps", {"workspace": "w"}))["stage"] == "extract"
        r = await call(
            client,
            "update_workspace",
            {"workspace": "w", "overrides": {"local_synonyms": {"Maduro": ["black cigar"]}}},
        )
        assert r["profile"]["changed"] is True
        g = await call(client, "get_next_steps", {"workspace": "w"})
        assert g["stage"] == "calibrate"
        assert g["steps"][0]["signal"] == "G15"  # the language question is still open
        assert "G10" in [s["signal"] for s in g["steps"]]
        r = await call(client, "update_workspace", {"workspace": "w", "preset": "nope"})
        assert r["error"] == "validation_error"


async def test_fr_ws_03_workspace_status_and_resources(
    server: MCPServer[Any], bucket: Path
) -> None:
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        created = await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice"},
        )
        ws_id = created["workspace"]["id"]
        st = await call(client, "get_workspace", {"workspace": "w"})
        assert st["corpus"]["documents"] == {"registered": 5}
        assert st["profile"]["status"] == "ok"
        assert len(st["profile"]["hash"]) == 64
        res = await client.read_resource(f"textloom://workspaces/{ws_id}/profile.json")
        assert '"profile_hash"' in getattr(res.contents[0], "text", "")
        info = await call(client, "get_server_info")
        assert info["models"]
        assert all("licence" in m for m in info["models"])
        assert any(s["name"] == "parse" for s in info["stages"])


async def test_g1_broken_ontology_source_is_reported(
    make_settings: MakeSettings, bucket: Path, tmp_path: Path
) -> None:
    bad = tmp_path / "bad.ttl"
    bad.write_text("@prefix : <x> . :a :b")
    settings = make_settings(
        ontology_sources=[{"name": "bad", "kind": "file", "uri": f"file://{bad}"}]
    )
    server = build_server(Services.from_settings(settings))
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        r = await call(
            client, "create_workspace", {"name": "w", "corpus": "docs", "ontology_source": "bad"}
        )
        assert not r["_is_error"]
        assert r["workspace"]["profile"]["status"] == "failed"
        g = await call(client, "get_next_steps", {"workspace": "w"})
    assert g["stage"] == "setup"
    assert g["steps"][0]["signal"] == "G1"


def test_tc_12_server_does_not_import_heavy_dependencies() -> None:
    code = (
        "import sys; from textloom.server.app import build_server; "
        "from textloom.cli import app; "
        "bad = [m for m in ('torch', 'transformers', 'docling', 'spacy') if m in sys.modules]; "
        "print(','.join(bad))"
    )
    src = str(Path(__file__).resolve().parents[2] / "src")
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONPATH": src},
    )
    assert out.stdout.strip() == ""


# ----------------------------------------------------------------------------- M1


@pytest.fixture
def job_server(make_settings: MakeSettings, tmp_path: Path) -> tuple[MCPServer[Any], Services]:
    settings = make_settings(
        default_preset="precise", exports=[{"name": "local", "uri": f"file://{tmp_path}/exports"}]
    )
    settings.model_cache = Path.home() / ".cache/textloom/models"
    services = Services.from_settings(settings)
    return build_server(services), services


async def test_nfr_tst_05_scripted_agent_runs_a_job_by_following_the_guide(
    job_server: tuple[MCPServer[Any], Services],
) -> None:
    """M1 exit gate, part 3: follow the guide from an empty server through a finished job,
    using only suggested tools and arguments (plus the confirm_token the tool returns)."""
    from textloom.core import jobs

    server, services = job_server
    visited: list[str] = []
    workspace: str | None = None
    async with Client(server) as client:
        guide = await call(client, "get_next_steps")
        for _ in range(12):
            step = next((s for s in guide["steps"] if s["actionable"]), None)
            if step is None or guide["stage"] in ("review", "maintain"):
                break
            visited.append(step["tool"])
            result = await call(client, step["tool"], step["args"])
            assert not result["_is_error"], result
            if result.get("confirm_token") and not result.get("confirmed"):
                # The user agreed with the preview: call again with the token.
                result = await call(
                    client, step["tool"], {**step["args"], "confirm_token": result["confirm_token"]}
                )
                assert result["confirmed"] is True
                jobs.run_worker(services)  # the worker process
            workspace = workspace or (result.get("workspace") or {}).get("name")
            guide = await call(
                client, "get_next_steps", {"workspace": workspace} if workspace else {}
            )
    assert visited[:3] == ["load_ontology", "register_corpus", "create_workspace"]
    # The guide asks about languages; its suggested answer asks for a survey first (G15).
    assert visited[3:5] == ["update_workspace", "survey_languages"]
    assert visited.index("survey_languages") < visited.index("start_extraction_job")
    assert "preview_extraction" in visited
    assert "start_extraction_job" in visited
    assert guide["stage"] in ("review", "maintain")
    ready = {d["id"]: d["status"] for d in guide["deliverables"]}
    assert ready["facts-graph"] == "ready"


async def test_fr_agt_03_job_and_export_need_confirmation(
    job_server: tuple[MCPServer[Any], Services], bucket: Path, tmp_path: Path
) -> None:
    from textloom.core import jobs

    server, services = job_server
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice", "preset": "precise"},
        )
        first = await call(client, "start_extraction_job", {"workspace": "w"})
        assert first["confirmed"] is False
        assert first["preview"]["to_process"] == 5
        bad = await call(
            client,
            "start_extraction_job",
            {"workspace": "w", "only_failed": True, "confirm_token": first["confirm_token"]},
        )
        assert bad["_is_error"]  # token bound to other arguments
        ok_ = await call(
            client,
            "start_extraction_job",
            {"workspace": "w", "confirm_token": first["confirm_token"]},
        )
        job_id = ok_["job"]
        jobs.run_worker(services)
        j = await call(client, "get_job", {"job": job_id})
        assert j["status"] == "succeeded"
        assert "Coverage by class" in j["_text"]
        facts = await call(client, "list_facts", {"workspace": "w", "status": "rejected"})
        assert facts["facts"]
        assert all(f["violated_rule"] for f in facts["facts"])
        fid = facts["facts"][0]["id"]
        ev = await call(client, "get_evidence", {"fact_id": fid, "workspace": "w"})
        assert set(ev["evidence"][0]["exact"]) == {"untrusted_text", "note"}
        assert "⚠ untrusted" in ev["_text"]
        pre = await call(
            client, "export_results", {"workspace": "w", "destination": "local", "format": "turtle"}
        )
        assert pre["confirmed"] is False
        done = await call(
            client,
            "export_results",
            {
                "workspace": "w",
                "destination": "local",
                "format": "turtle",
                "confirm_token": pre["confirm_token"],
            },
        )
        assert Path(done["target"].removeprefix("file://")).read_text().count("oa:Annotation")
        res = await client.read_resource(f"textloom://jobs/{job_id}/facts.ttl")
        assert "TextQuoteSelector" in getattr(res.contents[0], "text", "")
        missing = await call(client, "export_results", {"workspace": "w", "destination": "nowhere"})
        assert missing["error"] == "not_found"


async def test_tc_12_pipeline_preview_runs_on_a_worker_after_confirmation(
    job_server: tuple[MCPServer[Any], Services], bucket: Path
) -> None:
    """§4.3 step 2 (ADR 0018): the full preset on a few documents, as a worker task; the
    server stays light, nothing is saved as facts, and G10 counts only a finished preview."""
    from sqlalchemy import func, select

    from textloom.core import jobs
    from textloom.state.models import FactRow

    server, services = job_server
    async with Client(server) as client:
        await call(client, "register_corpus", {"name": "docs", "uris": [f"file://{bucket}/"]})
        await call(
            client,
            "create_workspace",
            {"name": "w", "corpus": "docs", "ontology_source": "cigars-slice", "preset": "precise"},
        )
        args = {"workspace": "w", "mode": "pipeline", "limit": 2}
        first = await call(client, "preview_extraction", args)
        assert first["confirmed"] is False
        assert len(first["preview"]["documents"]) == 2
        bad = await call(
            client,
            "preview_extraction",
            {**args, "limit": 3, "confirm_token": first["confirm_token"]},
        )
        assert bad["_is_error"]  # token bound to the arguments
        queued = await call(
            client, "preview_extraction", {**args, "confirm_token": first["confirm_token"]}
        )
        assert queued["status"] == "queued"
        assert "get_preview" in queued["next"]
        pending = await call(client, "get_preview", {"workspace": "w"})
        assert pending["status"] == "queued"
        guide = await call(client, "get_next_steps", {"workspace": "w"})
        assert any(st["signal"] == "G10" for st in guide["steps"])  # not done yet

        assert jobs.run_worker(services) == 0  # no job items; the preview ran
        done = await call(client, "get_preview", {"workspace": "w", "preview": queued["preview"]})
        assert done["status"] == "done", done
        assert done["current"] is True
        assert done["summary"]["documents"] == 2
        assert done["summary"]["facts"] >= 1
        fact = done["result"]["documents"][0]["facts"][0]
        assert set(fact["evidence"]) == {"untrusted_text", "note"}  # quoted (FR-AGT-05)
        guide = await call(client, "get_next_steps", {"workspace": "w"})
        assert not any(st["signal"] == "G10" for st in guide["steps"])
    with services.db.session() as s:
        assert s.scalar(select(func.count()).select_from(FactRow)) == 0
