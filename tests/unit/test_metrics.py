"""NFR-OPS-01: Prometheus metrics on the server (state gauges) and the worker (per stage)."""

from __future__ import annotations

import asyncio
import socket
import urllib.request
from pathlib import Path

import httpx

from tests.conftest import MakeSettings
from textloom import metrics
from textloom.core import corpora, jobs, workspaces
from textloom.core.services import Services
from textloom.server.app import build_server


def test_nfr_ops_01_registry_renders_prometheus_text() -> None:
    r = metrics.Registry()
    r.inc("textloom_stage_seconds_total", 0.25, stage="linking")
    r.inc("textloom_stage_seconds_total", 0.5, stage="linking")
    r.inc("textloom_facts_rejected_total", rule='domain "x"')
    text = r.render()
    assert "# TYPE textloom_stage_seconds_total counter" in text
    assert 'textloom_stage_seconds_total{stage="linking"} 0.75' in text
    assert 'textloom_facts_rejected_total{rule="domain \\"x\\""} 1' in text


def test_nfr_ops_01_worker_counts_stages_facts_and_candidates(
    make_settings: MakeSettings, bucket: Path
) -> None:
    settings = make_settings(default_preset="precise")
    settings.model_cache = Path.home() / ".cache/textloom/models"
    svc = Services.from_settings(settings)
    corpora.register_corpus(svc, "docs", [f"file://{bucket}/"], "t")
    asyncio.run(workspaces.create_workspace(svc, "w", "docs", "cigars-slice", "precise", "t"))
    before = metrics.WORKER.value("textloom_documents_total", outcome="done")
    jobs.create_job(svc, jobs.plan_job(svc, "w"), "t")
    jobs.run_worker(svc)
    assert metrics.WORKER.value("textloom_documents_total", outcome="done") - before == 5
    assert metrics.WORKER.value("textloom_stage_documents_total", stage="linguistic") >= 5
    assert metrics.WORKER.value("textloom_facts_total", status="valid") > 0
    assert 'textloom_stage_seconds_total{stage="validation"}' in metrics.WORKER.render()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    metrics.serve(port, host="127.0.0.1")
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as resp:
        assert resp.headers["Content-Type"].startswith("text/plain; version=0.0.4")
        assert b"textloom_candidate_occurrences_total" in resp.read()


async def test_nfr_ops_01_server_metrics_are_state_gauges(services: Services) -> None:
    app = build_server(services, http=True).streamable_http_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "# TYPE textloom_jobs gauge" in resp.text
    assert "textloom_info{version=" in resp.text
