"""NFR-DEP-04: job leases on Postgres, with concurrent workers (SQLite is single-worker)."""

from __future__ import annotations

import asyncio
import secrets
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import pytest
from sqlalchemy import create_engine, select, text, update

from tests.conftest import MakeSettings
from tests.contract.conftest import POSTGRES, require
from textloom.core import corpora, jobs, workspaces
from textloom.core.services import Services
from textloom.state.models import JobDocument, utcnow

pytestmark = pytest.mark.contract


@pytest.fixture
def pg_url() -> Iterator[str]:
    u = urlparse(POSTGRES)
    require(f"tcp://{u.hostname}:{u.port or 5432}", "Postgres")
    name = f"textloom_contract_{secrets.token_hex(4)}"
    admin = create_engine(POSTGRES, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield POSTGRES.rsplit("/", 1)[0] + "/" + name
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def svc(make_settings: MakeSettings, pg_url: str, bucket: Path) -> Services:
    settings = make_settings(default_preset="precise")
    settings.database_url = pg_url
    services = Services.from_settings(settings)  # runs the migrations on Postgres
    corpora.register_corpus(services, "docs", [f"file://{bucket}/"], "t")
    asyncio.run(workspaces.create_workspace(services, "w", "docs", "cigars-slice", "precise", "t"))
    jobs.create_job(services, jobs.plan_job(services, "w"), "t")
    return services


def test_nfr_dep_04_concurrent_workers_lease_each_item_once(svc: Services) -> None:
    def worker(i: int) -> list[int]:
        got: list[int] = []
        while (item := jobs.claim(svc, f"w{i}")) is not None:
            got.append(item)
        return got

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(8)))
    leased = Counter(i for r in results for i in r)
    assert len(leased) == 5
    assert set(leased.values()) == {1}  # no item handed out twice


def test_nfr_dep_04_expired_lease_is_taken_over_on_postgres(svc: Services) -> None:
    first = jobs.claim(svc, "dead-worker")
    assert first is not None
    with svc.db.session() as s:
        s.execute(
            update(JobDocument)
            .where(JobDocument.id == first)
            .values(lease_expires=utcnow() - timedelta(seconds=1))
        )
    others = {jobs.claim(svc, "w2") for _ in range(5)}
    assert first in others
    with svc.db.session() as s:
        row = s.scalar(select(JobDocument).where(JobDocument.id == first))
        assert row is not None
        assert row.lease_owner == "w2"
        assert row.attempts == 2
