"""OAuth 2.1 resource server: JWT validation, scopes, principals (NFR-SEC-01, NFR-SEC-02).

Over Streamable HTTP, the SDK's bearer middleware calls :class:`JwtTokenVerifier` and serves
RFC 9728 protected-resource metadata and ``401`` with ``WWW-Authenticate``. Over stdio the
caller is the local user (principal ``local``) with every scope.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, cast

import httpx
import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken

from textloom.errors import ForbiddenError

SCOPES = ("textloom:read", "textloom:run", "textloom:review", "textloom:submit", "textloom:admin")


@dataclass(frozen=True, slots=True)
class Principal:
    id: str
    scopes: frozenset[str]
    human: bool


LOCAL = Principal(id="local", scopes=frozenset(SCOPES), human=True)


class JwtTokenVerifier:
    """Validates JWTs against the issuer's JWKS (OIDC discovery). Scopes come from the
    ``scope``/``scp`` claims plus a configurable mapping from IdP groups."""

    def __init__(
        self,
        issuer: str,
        audience: str | None,
        scope_groups: dict[str, tuple[str, ...]] | None = None,
        jwks_url: str | None = None,
    ) -> None:
        self.issuer = issuer.rstrip("/")
        self.audience = audience
        self.scope_groups = scope_groups or {}
        self._jwks_url = jwks_url
        self._jwks: jwt.PyJWKClient | None = None

    async def _client(self) -> jwt.PyJWKClient:
        if self._jwks is None:
            url = self._jwks_url
            if url is None:
                async with httpx.AsyncClient(timeout=10) as http:
                    resp = await http.get(f"{self.issuer}/.well-known/openid-configuration")
                    resp.raise_for_status()
                    url = str(resp.json()["jwks_uri"])
            self._jwks = jwt.PyJWKClient(url, cache_keys=True)
        return self._jwks

    def scopes_for(self, claims: dict[str, Any]) -> list[str]:
        raw = claims.get("scope") or claims.get("scp") or ""
        scopes = set(raw.split() if isinstance(raw, str) else [str(s) for s in raw])
        groups: object = claims.get("groups")
        for group in cast(list[object], groups) if isinstance(groups, list) else []:
            scopes.update(self.scope_groups.get(str(group), ()))
        return sorted(s for s in scopes if s in SCOPES)

    def decode(self, token: str, key: Any) -> dict[str, Any]:
        return jwt.decode(
            token,
            key,
            algorithms=["RS256", "ES256", "PS256"],
            issuer=self.issuer,
            audience=self.audience,
            options={"require": ["exp", "iss", "sub"], "verify_aud": self.audience is not None},
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            client = await self._client()
            key = await asyncio.to_thread(client.get_signing_key_from_jwt, token)
            claims = self.decode(token, key.key)
        except (jwt.PyJWTError, httpx.HTTPError, KeyError):
            return None
        return AccessToken(
            token=token,
            client_id=str(claims.get("azp") or claims.get("client_id") or claims["sub"]),
            scopes=self.scopes_for(claims),
            expires_at=int(claims["exp"]),
            resource=self.audience,
            subject=str(claims["sub"]),
            claims={k: v for k, v in claims.items() if k in ("iss", "act", "groups", "typ")},
        )


def current_principal() -> Principal:
    """The caller. Without an HTTP access token (stdio), the local user."""
    token = get_access_token()
    if token is None:
        return LOCAL
    claims = token.claims or {}
    # An agent principal (client credentials) has no human subject distinct from the client.
    human = token.subject is not None and token.subject != token.client_id and "act" not in claims
    return Principal(
        id=token.subject or token.client_id, scopes=frozenset(token.scopes), human=human
    )


def require_scope(scope: str) -> Principal:
    principal = current_principal()
    if scope not in principal.scopes:
        raise ForbiddenError(
            f"this call needs the scope {scope}",
            hint="Ask an administrator to grant the scope (or the IdP group mapped to it).",
            details={"needed": scope},
        )
    return principal
