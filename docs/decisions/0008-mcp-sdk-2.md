# 0008. MCP Python SDK 2.x

- Status: accepted
- Date: 2026-11-29
- Requirements: TC-3, NFR-SEC-01, FR-AGT-01..06, NFR-TST-04

## Context

The specification was written against the 1.x SDK vocabulary (FastMCP). The installed
`mcp` is **2.3.0**, verified in the installed package:

- `FastMCP` is now `mcp.server.mcpserver.MCPServer`; `mcp.server.fastmcp` raises on import.
- Types live in the `mcp_types` package; fields are snake_case (`structured_content`,
  `is_error`, `read_only_hint`, `input_schema`).
- `mcp.client.Client` connects to an `MCPServer` in-process (used by tests), a URL
  (Streamable HTTP, through `httpx2`) or `StdioServerParameters`.
- Resource-server auth: `MCPServer(token_verifier=..., auth=AuthSettings(issuer_url,
  resource_server_url, required_scopes, validate_token_resource))`; the SDK serves RFC 9728
  metadata at `/.well-known/oauth-protected-resource/<path>` and `401` with `WWW-Authenticate`.
  `get_access_token()` gives the token inside a tool.
- A tool may return a `CallToolResult` directly (Markdown content + `structured_content`).

## Decision

Pin `mcp>=2.3,<3`. Tools return `CallToolResult` built by `server/results.py` (short Markdown,
structured content, `next` hint, typed error with `hint`). `httpx2` is declared as a direct
dependency because the Lakeloom client passes an `httpx2.AsyncClient` to the SDK transport.
JWTs are validated by our `JwtTokenVerifier` (PyJWT + JWKS from OIDC discovery) with
`validate_token_resource=False` because the verifier checks the audience itself.

## Consequences

- Tests use the in-process client, no sockets. The HTTP test uses Starlette's `TestClient`.
- The SDK 2.x API is young; re-read it on every upgrade and record differences here.
