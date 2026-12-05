"""NFR-TST-03 / FR-OUT-03: against the Lakeloom dev stack, as the textloom-agent principal:
create a draft, read its state, never approve; the test discards its own draft afterwards."""

from __future__ import annotations

import secrets
from pathlib import Path

import pytest
import yaml

from tests.contract.conftest import (
    LAKELOOM_MCP,
    LAKELOOM_MODEL,
    LAKELOOM_SECRET_FILE,
    LAKELOOM_TOKEN,
    require,
)
from textloom.config import Settings
from textloom.errors import ForbiddenError
from textloom.outputs.lakeloom_client import LakeloomSession, http_client_factory, proposal_id_of

pytestmark = pytest.mark.contract


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    require(LAKELOOM_MCP, "Lakeloom MCP")
    if not LAKELOOM_SECRET_FILE.exists():
        pytest.skip(f"no textloom-agent secret at {LAKELOOM_SECRET_FILE}")
    cfg = {"lakeloom": {"mcp_url": LAKELOOM_MCP, "token_url": LAKELOOM_TOKEN}}
    (tmp_path / "textloom.yaml").write_text(yaml.safe_dump(cfg))
    return Settings(
        config_file=tmp_path / "textloom.yaml",
        lakeloom_client_id="textloom-agent",
        lakeloom_client_secret_file=LAKELOOM_SECRET_FILE,
    )


async def test_fr_out_03_draft_is_created_read_and_never_approved(settings: Settings) -> None:
    connect = http_client_factory(settings)
    name = f"Textloom contract {secrets.token_hex(4)}"
    async with connect() as client:
        session = LakeloomSession(client, settings.file_config.lakeloom.tools)
        await session.verify()  # configured tool names exist in tools/list
        data = await session.call(
            "propose_add_concepts",
            {
                "model": LAKELOOM_MODEL,
                # A definition is sent because Lakeloom cannot create a term without one yet
                # (see the xfail test below and docs/lakeloom-integration.md).
                "terms": [{"name": name, "definition": "Created by a Textloom contract test."}],
                "note": "Textloom contract test (NFR-TST-03); discarded by the test.",
            },
        )
        pid = proposal_id_of(data)
        try:
            state = await session.call("get_proposal", {"proposal_id": pid})
            assert (state.get("proposal") or state).get("status") == "draft"
            # Textloom refuses to review, before anything reaches Lakeloom ...
            with pytest.raises(ForbiddenError):
                await session.call("review_proposal", {"proposal_id": pid, "decision": "approve"})
            # ... and Lakeloom refuses the agent principal too (no lakeloom:review scope).
            raw = await client.call_tool(
                "review_proposal", {"proposal_id": pid, "decision": "approve"}
            )
            assert raw.is_error
            state = await session.call("get_proposal", {"proposal_id": pid})
            assert (state.get("proposal") or state).get("status") == "draft"
        finally:
            dry = await client.call_tool("discard_proposal", {"proposal_id": pid})
            token = (dry.structured_content or {}).get("confirm_token")
            assert token, dry
            done = await client.call_tool(
                "discard_proposal", {"proposal_id": pid, "confirm_token": token}
            )
            assert not done.is_error


@pytest.mark.xfail(
    strict=True,
    reason="Lakeloom sends OpenMetadata a null description for a term without a definition "
    "(HTTP 400); Textloom never generates definitions (FR-CAN-05). "
    "Follow-up 6 in docs/lakeloom-integration.md.",
)
async def test_fr_can_05_term_without_definition_becomes_a_draft(settings: Settings) -> None:
    connect = http_client_factory(settings)
    async with connect() as client:
        session = LakeloomSession(client, settings.file_config.lakeloom.tools)
        data = await session.call(
            "propose_add_concepts",
            {
                "model": LAKELOOM_MODEL,
                "terms": [{"name": f"Textloom contract {secrets.token_hex(4)}"}],
            },
        )
        pid = proposal_id_of(data)
        dry = await client.call_tool("discard_proposal", {"proposal_id": pid})
        token = (dry.structured_content or {}).get("confirm_token")
        await client.call_tool("discard_proposal", {"proposal_id": pid, "confirm_token": token})
