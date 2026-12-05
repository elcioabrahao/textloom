"""Dev only: the M2 exit gate over the compose stack and the Lakeloom dev stack.

Phases (run them in order; state is kept in `.exit_gate_m2.json` next to this script):

    uv run python scripts/dev/exit_gate_m2.py run       # agent: corpus, workspace, job
    uv run python scripts/dev/exit_gate_m2.py mark      # curator: review marks
    uv run python scripts/dev/exit_gate_m2.py submit    # curator: drafts in Lakeloom
    uv run python scripts/dev/exit_gate_m2.py status    # anyone: submissions + guide

`run` uses the `textloom-dev-agent` principal (textloom:read, textloom:run). `mark` and
`submit` use the dev realm's human user `curator` (textloom:review, textloom:submit), standing
in for the person who reviews candidates. Between `submit` and the final `status`, a **human
approves the proposals in Lakeloom**; this script never calls `review_proposal`.

`mark` accepts the `term` and `synonym` candidates whose labels are listed with `--accept`
(default: the five term/synonym candidates with the highest confidence) and defers the rest.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx
import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

SERVER = "http://localhost:18000/mcp"
TOKEN_URL = "http://localhost:18080/realms/textloom/protocol/openid-connect/token"
STATE = Path(__file__).with_name(".exit_gate_m2.json")
MODEL = "cigars"


def agent_token() -> str:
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


def curator_token() -> str:
    resp = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "password",
            "client_id": "textloom-cli",
            "username": "curator",
            "password": "curator",
            "scope": "openid textloom:review textloom:submit",
        },
        timeout=20,
    )
    resp.raise_for_status()
    return str(resp.json()["access_token"])


async def call(client: Any, name: str, args: dict[str, Any], quiet: bool = False) -> dict[str, Any]:
    result = await client.call_tool(name, args)
    text = "".join(getattr(c, "text", "") for c in result.content)
    if result.is_error:
        raise SystemExit(f"{name} failed: {text}")
    if not quiet:
        print(f"--- {name}\n{text[:1500]}\n")
    return dict(result.structured_content or {})


def load() -> dict[str, Any]:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(state: dict[str, Any]) -> None:
    STATE.write_text(json.dumps(state, indent=2))


async def with_client(token: str, body: Any) -> Any:
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=300) as http,
        Client(streamable_http_client(SERVER, http_client=http)) as client,
    ):
        return await body(client)


async def phase_run(_args: argparse.Namespace) -> None:
    suffix = secrets.token_hex(3)
    ws = f"gate-{suffix}"

    async def body(client: Any) -> None:
        await call(client, "register_corpus", {"name": ws, "uris": ["s3://textloom-docs/cigars/"]})
        await call(
            client,
            "create_workspace",
            {
                "name": ws,
                "corpus": ws,
                "ontology_source": "cigars-lakeloom",
                "preset": "precise",
            },
        )
        first = await call(client, "start_extraction_job", {"workspace": ws})
        started = await call(
            client,
            "start_extraction_job",
            {"workspace": ws, "confirm_token": first["confirm_token"]},
        )
        save({"workspace": ws, "job": started["job"]})
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            job = await call(client, "get_job", {"job": started["job"]}, quiet=True)
            if job.get("status") in ("succeeded", "partial", "failed", "cancelled"):
                print(f"job {started['job']}: {job['status']}")
                break
            await asyncio.sleep(10)
        else:
            raise SystemExit("job did not finish in 30 minutes")
        guide = await call(client, "get_next_steps", {"workspace": ws})
        print(f"stage: {guide.get('stage')}")

    await with_client(agent_token(), body)


async def list_all(client: Any, ws: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cursor: int | None = None
    while True:
        args: dict[str, Any] = {"workspace": ws, "limit": 200}
        if cursor is not None:
            args["cursor"] = cursor
        page = await call(client, "list_candidates", args, quiet=True)
        out += page.get("candidates", [])
        cursor = page.get("next_cursor")
        if cursor is None:
            return out


async def phase_mark(args: argparse.Namespace) -> None:
    ws = load()["workspace"]

    async def body(client: Any) -> None:
        cands = await list_all(client, ws)
        pool = [c for c in cands if c["kind"] in ("term", "synonym")]
        pool.sort(key=lambda c: -float(c.get("confidence") or 0))
        if args.accept:
            wanted = {a.lower() for a in args.accept}
            chosen = [c for c in pool if c["label"]["untrusted_text"].lower() in wanted]
        else:
            chosen = pool[:5]
        keys = {c["key"] for c in chosen}
        marks = [{"candidate": c["key"], "mark": "accepted"} for c in chosen]
        rest = [c for c in cands if c["key"] not in keys]
        marks += [{"candidate": c["key"], "mark": "deferred"} for c in rest]
        print(f"{len(cands)} candidates; accepting:")
        for c in chosen:
            print(f"  {c['kind']:8} {c['label']['untrusted_text']!r} conf={c.get('confidence')}")
        await call(client, "mark_candidates", {"workspace": ws, "marks": marks})
        await call(client, "get_next_steps", {"workspace": ws})

    await with_client(curator_token(), body)


async def phase_submit(_args: argparse.Namespace) -> None:
    ws = load()["workspace"]

    async def body(client: Any) -> None:
        args = {"workspace": ws, "model": MODEL, "submit": True}
        plan = await call(client, "submit_to_lakeloom", args)
        await call(client, "submit_to_lakeloom", {**args, "confirm_token": plan["confirm_token"]})
        await call(client, "get_next_steps", {"workspace": ws})

    await with_client(curator_token(), body)


async def phase_status(_args: argparse.Namespace) -> None:
    ws = load()["workspace"]

    async def body(client: Any) -> None:
        await call(client, "get_submissions", {"workspace": ws, "refresh": True})
        guide = await call(client, "get_next_steps", {"workspace": ws})
        print(f"stage: {guide.get('stage')}")

    await with_client(agent_token(), body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("phase", choices=["run", "mark", "submit", "status"])
    parser.add_argument("--accept", nargs="*", help="candidate labels to accept (mark phase)")
    args = parser.parse_args()
    phases = {"run": phase_run, "mark": phase_mark, "submit": phase_submit, "status": phase_status}
    asyncio.run(phases[args.phase](args))


if __name__ == "__main__":
    main()
