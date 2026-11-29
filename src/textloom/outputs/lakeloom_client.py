"""Lakeloom MCP client as an agent principal (ADR 0002, docs/lakeloom-integration.md).

M0 needs only resource reads (ontology releases). Proposal submission arrives in M2. Tool
and resource names come from configuration; Textloom never calls ``review_proposal``.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx

from textloom.config import Settings
from textloom.errors import UpstreamUnavailableError


async def client_credentials_token(settings: Settings) -> str | None:
    """OAuth client-credentials token for the ``textloom-agent`` principal, if configured."""
    cfg = settings.file_config.lakeloom
    secret = settings.lakeloom_secret()
    if not (cfg.token_url and settings.lakeloom_client_id and secret):
        return None
    async with httpx.AsyncClient(timeout=30) as http:
        try:
            resp = await http.post(
                cfg.token_url,
                data={"grant_type": "client_credentials", "scope": "lakeloom:propose"},
                auth=(settings.lakeloom_client_id, secret),
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise UpstreamUnavailableError(
                f"cannot get a Lakeloom token: {type(exc).__name__}",
                hint="The operator should check the Lakeloom client id/secret and token URL.",
            ) from exc
    token = resp.json().get("access_token")
    return str(token) if token else None


def contents_to_bytes(contents: list[Any]) -> bytes | None:
    for item in contents:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            return text.encode("utf-8")
        blob = getattr(item, "blob", None)
        if isinstance(blob, str):
            return base64.b64decode(blob)
    return None


async def read_resource(settings: Settings, url: str, uri: str) -> bytes | None:
    import httpx2
    from mcp.client import Client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared.exceptions import MCPError

    token = await client_credentials_token(settings)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        async with (
            httpx2.AsyncClient(headers=headers, timeout=60) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            try:
                result = await client.read_resource(uri)
            except MCPError:
                return None
            return contents_to_bytes(list(result.contents))
    except (OSError, httpx2.HTTPError) as exc:
        raise UpstreamUnavailableError(
            f"Lakeloom at {url} is unreachable: {type(exc).__name__}",
            hint="Check that Lakeloom is running; the operator should check lakeloom.mcp_url.",
        ) from exc
