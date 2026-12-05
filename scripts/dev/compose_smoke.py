"""Dev only: end-to-end smoke test of deploy/compose through the HTTP MCP server.

As the `textloom-dev-agent` principal (Keycloak client credentials): register the S3 sample
corpus, create a workspace, start an extraction job (two-call confirm), wait for the worker,
and print the job report. Run after `docker compose -f deploy/compose/docker-compose.yml up`:

    uv run python scripts/dev/compose_smoke.py
"""

from __future__ import annotations

import asyncio
import secrets
import time
from typing import Any

import httpx
import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

SERVER = "http://localhost:18000/mcp"
TOKEN_URL = "http://localhost:18080/realms/textloom/protocol/openid-connect/token"


def token() -> str:
    resp = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": "textloom-dev-agent",
            "client_secret": "dev-agent-secret-not-for-production",
        },
        timeout=20,
    )
    resp.raise_for_status()
    return str(resp.json()["access_token"])


async def call(client: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    result = await client.call_tool(name, args)
    text = "".join(getattr(c, "text", "") for c in result.content)
    if result.is_error:
        raise SystemExit(f"{name} failed: {text}")
    print(f"--- {name}\n{text[:600]}\n")
    return dict(result.structured_content or {})


async def main() -> None:
    suffix = secrets.token_hex(3)
    corpus, workspace = f"smoke-{suffix}", f"smoke-{suffix}"
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token()}"}, timeout=120) as http,
        Client(streamable_http_client(SERVER, http_client=http)) as client,
    ):
        await call(
            client, "register_corpus", {"name": corpus, "uris": ["s3://textloom-docs/cigars/"]}
        )
        await call(
            client,
            "create_workspace",
            {
                "name": workspace,
                "corpus": corpus,
                "ontology_source": "cigars-file",
                "preset": "precise",
            },
        )
        first = await call(client, "start_extraction_job", {"workspace": workspace})
        started = await call(
            client,
            "start_extraction_job",
            {"workspace": workspace, "confirm_token": first["confirm_token"]},
        )
        job = started["job"]
        deadline = time.monotonic() + 900
        while time.monotonic() < deadline:
            result = await client.call_tool("get_job", {"job": job})
            status = (result.structured_content or {}).get("status")
            if status in ("succeeded", "partial", "failed", "cancelled"):
                print("".join(getattr(c, "text", "") for c in result.content)[:2000])
                if status != "succeeded":
                    raise SystemExit(f"job ended {status}")
                return
            await asyncio.sleep(5)
        raise SystemExit("job did not finish in 15 minutes")


if __name__ == "__main__":
    asyncio.run(main())
