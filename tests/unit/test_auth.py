"""NFR-SEC-01, NFR-SEC-02: JWT validation, scopes, 401 with WWW-Authenticate."""

from __future__ import annotations

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from tests.conftest import MakeSettings
from textloom.core.services import Services
from textloom.errors import ValidationError
from textloom.server.app import build_server, http_app
from textloom.server.auth import JwtTokenVerifier

ISSUER = "https://idp.example.invalid/realms/textloom"


@pytest.fixture(scope="module")
def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _FakeJwks:
    def __init__(self, key: rsa.RSAPrivateKey) -> None:
        self._key = key

    def get_signing_key_from_jwt(self, _token: str) -> Any:
        return type("K", (), {"key": self._key.public_key()})()


def _token(key: rsa.RSAPrivateKey, **claims: Any) -> str:
    base = {
        "iss": ISSUER,
        "sub": "user-1",
        "aud": "textloom",
        "exp": int(time.time()) + 300,
        "azp": "assistant",
        "scope": "textloom:read textloom:run openid",
    }
    base.update(claims)
    return jwt.encode(base, key, algorithm="RS256")


def _verifier(key: rsa.RSAPrivateKey) -> JwtTokenVerifier:
    v = JwtTokenVerifier(ISSUER, "textloom", {"curators": ("textloom:review",)})
    v._jwks = _FakeJwks(key)  # type: ignore[assignment]
    return v


async def test_nfr_sec_02_scopes_from_claims_and_groups(key: rsa.RSAPrivateKey) -> None:
    tok = await _verifier(key).verify_token(_token(key, groups=["curators"]))
    assert tok is not None
    assert tok.scopes == ["textloom:read", "textloom:review", "textloom:run"]
    assert tok.subject == "user-1"
    assert tok.client_id == "assistant"


@pytest.mark.parametrize(
    "claims",
    [{"iss": "https://evil.invalid"}, {"aud": "other"}, {"exp": int(time.time()) - 10}],
)
async def test_nfr_sec_01_invalid_tokens_are_rejected(
    key: rsa.RSAPrivateKey, claims: dict[str, Any]
) -> None:
    assert await _verifier(key).verify_token(_token(key, **claims)) is None


async def test_nfr_sec_01_wrong_signature(key: rsa.RSAPrivateKey) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert await _verifier(key).verify_token(_token(other)) is None


def test_nfr_sec_01_http_requires_bearer_token(make_settings: MakeSettings) -> None:
    settings = make_settings()
    settings.oidc_issuer = ISSUER
    settings.oidc_audience = "textloom"
    settings.resource_url = "http://testserver/mcp"
    app = http_app(Services.from_settings(settings))
    with TestClient(app) as client:
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r.status_code == 401
        assert "Bearer" in r.headers.get("www-authenticate", "")
        meta = client.get("/.well-known/oauth-protected-resource/mcp")
        assert meta.status_code == 200
        assert ISSUER in str(meta.json()["authorization_servers"])
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").json()["state_store"] is True


def test_production_http_without_auth_is_refused(make_settings: MakeSettings) -> None:
    settings = make_settings()
    settings.env = "production"
    with pytest.raises(ValidationError):
        build_server(Services.from_settings(settings), http=True)


def test_nfr_sec_02_client_credentials_tokens_are_never_human() -> None:
    from textloom.server.auth import is_human

    # Keycloak service account: sub is a user id, azp the client, plus a client_id claim.
    assert not is_human("9f1c-sa", "textloom-agent", {"client_id": "textloom-agent"})
    assert not is_human("abc@clients", "abc", {"gty": "client-credentials"})  # Auth0
    assert not is_human("textloom-agent", "textloom-agent", {})  # sub == client id
    assert not is_human("u-1", "cli", {"act": {"sub": "agent"}})  # delegated
    assert is_human("u-1", "textloom-cli", {"groups": ["curators"]})
