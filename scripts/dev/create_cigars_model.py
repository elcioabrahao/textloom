"""Dev only: create the `cigars` model in the local Lakeloom and propose its 2.1.0 content.

1. `create_model cigars` (needs `lakeloom:admin`; uses the dev `lakeloom-admin-agent`).
2. `import_model cigars` with tests/fixtures/ontology/cigars-2.1.0/ontology.ttl, which creates
   a **proposal**, then `submit_proposal` so a reviewer sees it.
3. A human approves the proposal in Lakeloom (`review_proposal`). This script never does.

Both Lakeloom tools use the two-call confirm pattern; `--yes` confirms after printing each
preview. Run it yourself:

    uv run python scripts/dev/create_cigars_model.py          # previews only
    uv run python scripts/dev/create_cigars_model.py --yes    # create and propose
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[2]
REALM_JSON = ROOT.parent / "lakeloom/deploy/compose/keycloak-realm.json"
ONTOLOGY = ROOT / "tests/fixtures/ontology/cigars-2.1.0/ontology.ttl"
MCP_URL = "http://localhost:8000/mcp"
TOKEN_URL = "http://localhost:8180/realms/lakeloom/protocol/openid-connect/token"


def token() -> str:
    client = next(
        c
        for c in json.loads(REALM_JSON.read_text())["clients"]
        if c["clientId"] == "lakeloom-admin-agent"
    )
    return httpx.post(
        TOKEN_URL,
        data={"grant_type": "client_credentials", "scope": "lakeloom:propose lakeloom:admin"},
        auth=(client["clientId"], client["secret"]),
        timeout=20,
    ).json()["access_token"]


def show(result: Any) -> dict[str, Any]:
    print("".join(getattr(c, "text", "") for c in result.content)[:1500])
    return dict(result.structured_content or {})


def find_token(data: Any) -> str | None:
    if isinstance(data, dict):
        for k, v in data.items():
            if k == "confirm_token" and isinstance(v, str):
                return v
            found = find_token(v)
            if found:
                return found
    return None


async def main(confirm: bool) -> None:
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token()}"}, timeout=300) as http,
        Client(streamable_http_client(MCP_URL, http_client=http)) as lk,
    ):
        models = show(await lk.call_tool("list_models", {}))
        if "cigars" not in json.dumps(models):
            args = {
                "name": "cigars",
                "display_name": "Cigars",
                "description": "Semantic model of the cigar domain (cigars ontology 2.1.0).",
            }
            preview = show(await lk.call_tool("create_model", args))
            if not confirm:
                return
            show(await lk.call_tool("create_model", {**args, "confirm_token": find_token(preview)}))
        args = {
            "model": "cigars",
            "content": ONTOLOGY.read_text(encoding="utf-8"),
            "format": "turtle",
            "mode": "merge",
        }
        preview = show(await lk.call_tool("import_model", args))
        if not confirm:
            return
        done = show(
            await lk.call_tool("import_model", {**args, "confirm_token": find_token(preview)})
        )
        pid = done.get("proposal", {}).get("id") or done.get("proposal_id")
        if pid:
            show(await lk.call_tool("submit_proposal", {"proposal_id": pid}))
            print(f"\nProposal {pid} submitted: approve it in Lakeloom as a human reviewer.")


if __name__ == "__main__":
    asyncio.run(main("--yes" in sys.argv))
