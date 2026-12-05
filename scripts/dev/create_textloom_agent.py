"""Dev only: add the `textloom-agent` client to the local Lakeloom Keycloak realm.

The client mirrors `lakeloom-agent` (client credentials, audience mapper `audience-lakeloom`)
with default scopes `lakeloom:read lakeloom:propose` and **no optional scopes**, so it can
never obtain `lakeloom:review`, `publish` or `admin` (docs/lakeloom-integration.md §3.5).
The generated secret is written to ~/.config/textloom/lakeloom_client_secret (mode 600) and
never printed.

Lakeloom's dev realm file now defines `textloom-agent` itself; on such a stack this script
only writes the realm's dev secret to the secret file. Run it yourself (it uses the dev
Keycloak admin account from the container environment):

    uv run python scripts/dev/create_textloom_agent.py
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
from pathlib import Path

import httpx

BASE = "http://localhost:8180"
REALM = "lakeloom"
CONTAINER = "lakeloom-keycloak-1"
REALM_JSON = Path(__file__).resolve().parents[3] / "lakeloom/deploy/compose/keycloak-realm.json"
SECRET_FILE = Path("~/.config/textloom/lakeloom_client_secret").expanduser()


def main() -> None:
    env = subprocess.run(
        [
            "docker",
            "inspect",
            CONTAINER,
            "--format",
            "{{range .Config.Env}}{{println .}}{{end}}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    kv = dict(line.split("=", 1) for line in env.splitlines() if "=" in line)
    token = httpx.post(
        f"{BASE}/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": kv["KC_BOOTSTRAP_ADMIN_USERNAME"],
            "password": kv["KC_BOOTSTRAP_ADMIN_PASSWORD"],
        },
        timeout=20,
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    api = f"{BASE}/admin/realms/{REALM}"
    if httpx.get(f"{api}/clients", params={"clientId": "textloom-agent"}, headers=h).json():
        # Lakeloom's realm file defines the client since the textloom-integration fix; keep
        # the local secret file in step with it.
        realm_secret = next(
            (
                c.get("secret")
                for c in json.loads(REALM_JSON.read_text())["clients"]
                if c["clientId"] == "textloom-agent"
            ),
            None,
        )
        if realm_secret:
            SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
            SECRET_FILE.write_text(realm_secret)
            os.chmod(SECRET_FILE, 0o600)
            print("textloom-agent comes from Lakeloom's realm file; secret file updated")
        else:
            print("textloom-agent already exists; nothing changed")
        return
    template = next(
        c
        for c in json.loads(REALM_JSON.read_text())["clients"]
        if c["clientId"] == "lakeloom-agent"
    )
    secret = secrets.token_urlsafe(32)
    rep = {
        "clientId": "textloom-agent",
        "name": "Textloom (agent principal)",
        "description": "Textloom creates draft proposals; it never reviews.",
        "protocol": "openid-connect",
        "publicClient": False,
        "serviceAccountsEnabled": True,
        "standardFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "secret": secret,
        "protocolMappers": [
            {k: v for k, v in m.items() if k != "id"} for m in template.get("protocolMappers", [])
        ],
    }
    httpx.post(f"{api}/clients", json=rep, headers=h).raise_for_status()
    cid = httpx.get(f"{api}/clients", params={"clientId": "textloom-agent"}, headers=h).json()[0][
        "id"
    ]
    scopes = {s["name"]: s["id"] for s in httpx.get(f"{api}/client-scopes", headers=h).json()}
    for s in httpx.get(f"{api}/clients/{cid}/optional-client-scopes", headers=h).json():
        httpx.delete(f"{api}/clients/{cid}/optional-client-scopes/{s['id']}", headers=h)
    current = {
        s["name"] for s in httpx.get(f"{api}/clients/{cid}/default-client-scopes", headers=h).json()
    }
    for name in ("basic", "service_account", "lakeloom:read", "lakeloom:propose"):
        if name not in current and name in scopes:
            httpx.put(f"{api}/clients/{cid}/default-client-scopes/{scopes[name]}", headers=h)
    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    SECRET_FILE.write_text(secret)
    os.chmod(SECRET_FILE, 0o600)
    access = httpx.post(
        f"{BASE}/realms/{REALM}/protocol/openid-connect/token",
        data={"grant_type": "client_credentials"},
        auth=("textloom-agent", secret),
    ).json()["access_token"]
    claims = json.loads(base64.urlsafe_b64decode(access.split(".")[1] + "==="))
    print("textloom-agent created; token scopes:", claims.get("scope"))


if __name__ == "__main__":
    main()
