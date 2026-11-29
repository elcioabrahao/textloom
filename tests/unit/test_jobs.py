"""FR-EXT-10, NFR-DEP-04, FR-DOC-04: jobs are resumable per document and isolate failures."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from tests.conftest import MakeSettings
from textloom.core import corpora, jobs, workspaces
from textloom.core.services import Services
from textloom.errors import ConflictError
from textloom.state.models import Job, JobDocument, utcnow


@pytest.fixture
def svc(make_settings: MakeSettings, tmp_path: Path) -> Services:
    s = make_settings(default_preset="precise")
    s.model_cache = Path.home() / ".cache/textloom/models"
    return Services.from_settings(s)


def _setup(svc: Services, bucket: Path) -> None:
    corpora.register_corpus(svc, "docs", [f"file://{bucket}/"], "t")
    asyncio.run(workspaces.create_workspace(svc, "w", "docs", "cigars-slice", "precise", "t"))


def _job(svc: Services, job_id: str) -> Job:
    with svc.db.session() as s:
        j = s.get(Job, job_id)
        assert j is not None
        return j


def test_fr_ext_10_job_runs_and_reuses_unchanged_documents(svc: Services, bucket: Path) -> None:
    _setup(svc, bucket)
    job_id = jobs.create_job(svc, jobs.plan_job(svc, "w"), "t")
    assert jobs.run_worker(svc) == 5
    j = _job(svc, job_id)
    assert j.status == "succeeded"
    assert j.counts["documents"] == {"done": 5}
    assert j.report["facts_by_status"]["valid"] >= 3
    # FR-DOC-04: nothing changed -> the next job reuses every document.
    plan = jobs.plan_job(svc, "w")
    assert plan.estimate["reused"] == 5
    second = jobs.create_job(svc, plan, "t")
    assert _job(svc, second).status == "succeeded"
    assert jobs.run_worker(svc) == 0
    assert _job(svc, second).report["facts_by_status"] == j.report["facts_by_status"]


def test_fr_ext_10_expired_lease_is_taken_over(svc: Services, bucket: Path) -> None:
    _setup(svc, bucket)
    job_id = jobs.create_job(svc, jobs.plan_job(svc, "w"), "t")
    crashed = jobs.claim(svc, "dead-worker")
    assert crashed is not None
    assert jobs.claim(svc, "w2") != crashed  # leased items are not handed out twice
    with svc.db.session() as s:
        s.execute(
            update(JobDocument)
            .where(JobDocument.id == crashed)
            .values(lease_expires=utcnow() - timedelta(seconds=1))
        )
        s.execute(
            update(JobDocument)
            .where(JobDocument.id != crashed, JobDocument.state == "leased")
            .values(state="pending", lease_owner=None)
        )
    jobs.run_worker(svc, owner="w3")
    assert _job(svc, job_id).status == "succeeded"


def test_fr_ext_10_one_failure_does_not_lose_the_others(svc: Services, bucket: Path) -> None:
    _setup(svc, bucket)
    (bucket / "06-broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
    corpora.refresh_corpus(svc, "docs", "t")
    job_id = jobs.create_job(svc, jobs.plan_job(svc, "w"), "t")
    jobs.run_worker(svc)
    j = _job(svc, job_id)
    assert j.status == "partial"
    assert j.counts["documents"] == {"done": 5, "failed": 1}
    assert j.report["failed"][0]["uri"].endswith("06-broken.pdf")
    # Retry only the failed one (G3).
    plan = jobs.plan_job(svc, "w", only_failed=True)
    assert [u for _d, u, _s, _m in plan.to_process] == [f"file://{bucket}/06-broken.pdf"]


def test_fr_ext_10_cancel_and_single_active_job(svc: Services, bucket: Path) -> None:
    _setup(svc, bucket)
    job_id = jobs.create_job(svc, jobs.plan_job(svc, "w"), "t")
    with pytest.raises(ConflictError):
        jobs.plan_job(svc, "w")
    jobs.run_worker(svc, max_items=2)
    jobs.cancel_job(svc, job_id, "t")
    assert jobs.run_worker(svc) == 0
    j = _job(svc, job_id)
    assert j.status == "cancelled"
    with svc.db.session() as s:
        states = sorted(s.scalars(select(JobDocument.state).where(JobDocument.job_id == job_id)))
    assert states.count("done") == 2
    assert states.count("cancelled") == 3
