"""FR-AGT-04: a Lakeloom handshake failure is a typed upstream error, not a crash."""

from __future__ import annotations

from typing import Any

import pytest
from mcp.shared.exceptions import MCPError

from textloom.config import Settings
from textloom.errors import UpstreamUnavailableError
from textloom.outputs import lakeloom_client


class RefusingClient:
    """Stands in for mcp.client.Client when the server refuses the handshake.

    The SDK reports it as an ExceptionGroup from its task group (seen live: Lakeloom answered
    421 Invalid Host header to a request sent to host.docker.internal).
    """

    def __init__(self, *_a: Any, **_k: Any) -> None:
        pass

    async def __aenter__(self) -> Any:
        raise ExceptionGroup("unhandled errors in a TaskGroup", [MCPError(-32600, "refused")])

    async def __aexit__(self, *_a: Any) -> None:
        return None


@pytest.fixture
def refusing(monkeypatch: pytest.MonkeyPatch) -> None:
    import mcp.client

    monkeypatch.setattr(mcp.client, "Client", RefusingClient)


async def test_fr_agt_04_read_resource_handshake_refused_is_upstream_error(
    refusing: None,
) -> None:
    with pytest.raises(UpstreamUnavailableError) as info:
        await lakeloom_client.read_resource(Settings(), "http://lakeloom:8000/mcp", "x://y")
    assert "refused" in str(info.value)
    assert info.value.hint


async def test_fr_agt_04_client_factory_handshake_refused_is_upstream_error(
    refusing: None,
) -> None:
    settings = Settings(lakeloom_url="http://lakeloom:8000/mcp")
    connect = lakeloom_client.http_client_factory(settings)
    with pytest.raises(UpstreamUnavailableError):
        async with connect():
            pass
