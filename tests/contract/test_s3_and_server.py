"""NFR-TST-03 / NFR-DEP-03: the S3 sample corpus, Keycloak principals and the HTTP server."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from tests.conftest import FULL, FULL_SHAPES
from tests.contract.conftest import KEYCLOAK, S3_ENDPOINT, S3_KEY, S3_SECRET, SERVER, require
from textloom.config import Settings
from textloom.core import corpora, preview, workspaces
from textloom.core.services import Services
from textloom.server.auth import JwtTokenVerifier, is_human

pytestmark = pytest.mark.contract
REALM = f"{KEYCLOAK}/realms/textloom"


def _token(data: dict[str, str]) -> str:
    resp = httpx.post(f"{REALM}/protocol/openid-connect/token", data=data, timeout=20)
    resp.raise_for_status()
    return str(resp.json()["access_token"])


def agent_token() -> str:
    return _token(
        {
            "grant_type": "client_credentials",
            "client_id": "textloom-dev-agent",
            "client_secret": "dev-agent-secret-not-for-production",
        }
    )


def curator_token() -> str:
    return _token(
        {
            "grant_type": "password",
            "client_id": "textloom-cli",
            "username": "curator",
            "password": "curator",
            "scope": "openid textloom:review",
        }
    )


def test_nfr_tst_03_s3_corpus_is_registered_and_previewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    require(S3_ENDPOINT, "S3 (SeaweedFS)")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", S3_KEY)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", S3_SECRET)
    cfg: dict[str, Any] = {
        "buckets": [
            {
                "name": "sample",
                "uri": "s3://textloom-docs/cigars/",
                "storage_options": {"key": "AWS_ACCESS_KEY_ID", "secret": "AWS_SECRET_ACCESS_KEY"},
                "storage_options_static": {"endpoint_url": S3_ENDPOINT},
            }
        ],
        "ontology_sources": [
            {
                "name": "cigars",
                "kind": "file",
                "uri": f"file://{FULL.resolve()}",
                "shapes_uri": f"file://{FULL_SHAPES.resolve()}",
            }
        ],
    }
    (tmp_path / "textloom.yaml").write_text(yaml.safe_dump(cfg))
    svc = Services.from_settings(
        Settings(
            config_file=tmp_path / "textloom.yaml",
            database_url=f"sqlite:///{tmp_path / 'state.db'}",
            cache_dir=tmp_path / "cache",
        )
    )
    corpus = corpora.register_corpus(svc, "s3", ["s3://textloom-docs/cigars/"], "t")
    assert corpus.added == 15
    assert not corpus.access_errors
    asyncio.run(workspaces.create_workspace(svc, "w", "s3", "cigars", "precise", "t"))
    uri = "s3://textloom-docs/cigars/01-vitolas.txt"
    res = asyncio.run(preview.preview_extraction(svc, "w", uris=[uri]))
    assert res["summary"]["documents"] == 1
    assert res["summary"]["mentions"] > 5


async def test_nfr_sec_02_keycloak_agent_and_person_principals() -> None:
    require(KEYCLOAK, "Keycloak")
    verifier = JwtTokenVerifier(
        "http://localhost:18080/realms/textloom",
        "textloom",
        {"curators": ("textloom:read", "textloom:review", "textloom:submit")},
    )
    agent = await verifier.verify_token(agent_token())
    assert agent is not None
    assert set(agent.scopes) == {"textloom:read", "textloom:run"}
    assert not is_human(agent.subject, agent.client_id, agent.claims or {})
    person = await verifier.verify_token(curator_token())
    assert person is not None
    assert "textloom:review" in person.scopes
    assert is_human(person.subject, person.client_id, person.claims or {})


async def test_nfr_sec_01_http_server_accepts_keycloak_tokens_and_enforces_scopes() -> None:
    require(SERVER, "Textloom server")
    require(KEYCLOAK, "Keycloak")
    import httpx2
    from mcp.client import Client
    from mcp.client.streamable_http import streamable_http_client

    headers = {"Authorization": f"Bearer {agent_token()}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=60) as http,
        Client(streamable_http_client(f"{SERVER}/mcp", http_client=http)) as client,
    ):
        names = {t.name for t in (await client.list_tools()).tools}
        assert {"get_next_steps", "mark_candidates", "get_preview"} <= names
        info = await client.call_tool("get_server_info", {})
        assert not info.is_error
        marked = await client.call_tool(
            "mark_candidates", {"workspace": "nope", "marks": [{"key": "x", "mark": "accepted"}]}
        )
        assert marked.is_error  # an agent never marks (no review scope, not a person)
        text = "".join(getattr(c, "text", "") for c in marked.content)
        assert "forbidden" in text
