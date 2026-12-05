"""Contract tests (NFR-TST-03): run with ``uv run pytest -m contract`` against
``deploy/compose`` (S3, Keycloak, Postgres, server) and the Lakeloom dev stack.

Endpoints default to the compose host ports; override with the variables below. A test is
skipped when its service is not reachable, so ``-m contract`` reports what was covered.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path
from urllib.parse import urlparse

import pytest

S3_ENDPOINT = os.environ.get("TEXTLOOM_CONTRACT_S3", "http://localhost:18333")
S3_KEY = os.environ.get("TEXTLOOM_CONTRACT_S3_KEY", "textloom-dev")
S3_SECRET = os.environ.get("TEXTLOOM_CONTRACT_S3_SECRET", "textloom-dev-secret-not-for-production")
KEYCLOAK = os.environ.get("TEXTLOOM_CONTRACT_KEYCLOAK", "http://localhost:18080")
SERVER = os.environ.get("TEXTLOOM_CONTRACT_SERVER", "http://localhost:18000")
POSTGRES = os.environ.get(
    "TEXTLOOM_CONTRACT_POSTGRES", "postgresql+pg8000://textloom:textloom@localhost:15432/textloom"
)
LAKELOOM_MCP = os.environ.get("TEXTLOOM_CONTRACT_LAKELOOM", "http://localhost:8000/mcp")
LAKELOOM_TOKEN = os.environ.get(
    "TEXTLOOM_CONTRACT_LAKELOOM_TOKEN_URL",
    "http://localhost:8180/realms/lakeloom/protocol/openid-connect/token",
)
LAKELOOM_SECRET_FILE = Path(
    os.environ.get(
        "TEXTLOOM_CONTRACT_LAKELOOM_SECRET_FILE", "~/.config/textloom/lakeloom_client_secret"
    )
).expanduser()
LAKELOOM_MODEL = os.environ.get("TEXTLOOM_CONTRACT_LAKELOOM_MODEL", "cigars")

pytestmark = pytest.mark.contract


def reachable(url: str) -> bool:
    u = urlparse(url if "://" in url else f"tcp://{url}")
    host, port = u.hostname or "localhost", u.port or (443 if u.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def require(url: str, what: str) -> None:
    if not reachable(url):
        pytest.skip(f"{what} not reachable at {url} (start deploy/compose)")
