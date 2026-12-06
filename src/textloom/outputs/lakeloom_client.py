"""Lakeloom MCP client as an agent principal (ADR 0002, docs/lakeloom-integration.md).

M0 needs only resource reads (ontology releases). Proposal submission arrives in M2. Tool
and resource names come from configuration; Textloom never calls ``review_proposal``.
"""

from __future__ import annotations

import base64
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from typing import Any, cast

import httpx

from textloom import tracing
from textloom.config import Settings
from textloom.errors import ForbiddenError, UpstreamUnavailableError, ValidationError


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
    except Exception as exc:
        found = transport_failure(exc)
        if found is None:
            raise
        raise unreachable(url, found) from exc


def transport_failure(exc: BaseException) -> BaseException | None:
    """The network or MCP handshake error inside ``exc``, which the SDK may wrap in an
    ExceptionGroup from its task group; None when ``exc`` is something else."""
    import httpx2
    from mcp.shared.exceptions import MCPError

    if isinstance(exc, OSError | httpx2.HTTPError | MCPError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in cast(BaseExceptionGroup[BaseException], exc).exceptions:
            found = transport_failure(inner)
            if found is not None:
                return found
    return None


def unreachable(url: str, exc: BaseException) -> UpstreamUnavailableError:
    """FR-AGT-04: a typed error for a Lakeloom that cannot be reached or refuses us."""
    return UpstreamUnavailableError(
        f"Lakeloom at {url} is unreachable or refused the connection: {type(exc).__name__}: {exc}",
        hint="Check that Lakeloom is running and accepts this host name (its DNS-rebinding "
        "protection refuses unknown Host headers); the operator should check lakeloom.mcp_url.",
    )


# --------------------------------------------------------------------------- proposals (M2)

ClientFactory = Callable[[], AbstractAsyncContextManager[Any]]
REQUIRED_TOOLS = (
    "propose_add_concepts",
    "propose_add_relation",
    "propose_change",
    "submit_proposal",
    "get_proposal",
)


def http_client_factory(settings: Settings) -> ClientFactory:
    """An MCP client to Lakeloom over Streamable HTTP, as the agent principal."""
    cfg = settings.file_config.lakeloom
    url = cfg.mcp_url or settings.lakeloom_url
    if not url:
        raise UpstreamUnavailableError(
            "no Lakeloom endpoint is configured",
            hint="The operator should set lakeloom.mcp_url (or TEXTLOOM_LAKELOOM_URL).",
        )

    @asynccontextmanager
    async def connect() -> AsyncGenerator[Any]:
        import httpx2
        from mcp.client import Client
        from mcp.client.streamable_http import streamable_http_client

        token = await client_credentials_token(settings)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with AsyncExitStack() as stack:
            try:
                http = await stack.enter_async_context(
                    httpx2.AsyncClient(headers=headers, timeout=120)
                )
                client = await stack.enter_async_context(
                    Client(streamable_http_client(url, http_client=http))
                )
            except Exception as exc:  # the handshake: any transport or MCP refusal
                found = transport_failure(exc)
                if found is None:
                    raise
                raise unreachable(url, found) from exc
            try:
                yield client
            except (OSError, httpx2.HTTPError) as exc:
                raise unreachable(url, exc) from exc

    return connect


class LakeloomSession:
    """Calls Lakeloom tools by their configured names; never ``review_proposal``."""

    def __init__(self, client: Any, tools: dict[str, str]) -> None:
        self._client = client
        self._tools = tools

    async def verify(self) -> None:
        listed = {t.name for t in (await self._client.list_tools()).tools}
        missing = [k for k in REQUIRED_TOOLS if self._tools.get(k, k) not in listed]
        if missing:
            raise UpstreamUnavailableError(
                f"Lakeloom does not offer {missing} under the configured names",
                hint="The operator should map the tool names in lakeloom.tools "
                "(check Lakeloom's tools/list).",
            )

    async def call(self, key: str, args: dict[str, Any]) -> dict[str, Any]:
        if key == "review_proposal":  # defence in depth: Textloom never reviews (ADR 0002)
            raise ForbiddenError(
                "Textloom never reviews proposals", hint="A human reviewer approves in Lakeloom."
            )
        with tracing.span("lakeloom.call", tool=key) as current:  # NFR-OPS-01
            result = await self._client.call_tool(self._tools.get(key, key), args)
            tracing.set_attributes(current, is_error=bool(result.is_error))
        data = dict(result.structured_content or {})
        if result.is_error:
            text = "".join(getattr(c, "text", "") for c in result.content)
            # Lakeloom nests its typed error: {"error": {"code", "message", "hint"}}.
            err: object = data.get("error")
            body = cast(dict[str, Any], err) if isinstance(err, dict) else data
            code = str(
                body.get("code") or (err if isinstance(err, str) else "") or "upstream_error"
            )
            message = str(body.get("message") or text)[:500]
            hint = str(body.get("hint") or "See Lakeloom's message.")
            if code in ("validation_error", "conflict", "not_found", "forbidden"):
                raise ValidationError(
                    f"Lakeloom refused {key}: {message}",
                    hint=hint,
                    details={"lakeloom_error": code},
                )
            raise UpstreamUnavailableError(f"Lakeloom error in {key}: {message}", hint=hint)
        return data


def proposal_id_of(data: dict[str, Any]) -> str:
    proposal: object = data.get("proposal")
    nested = cast(dict[str, Any], proposal) if isinstance(proposal, dict) else {}
    pid = data.get("proposal_id") or nested.get("id")
    if not pid:
        raise UpstreamUnavailableError(
            "Lakeloom returned no proposal id", hint="Check Lakeloom's version and tool contract."
        )
    return str(pid)
