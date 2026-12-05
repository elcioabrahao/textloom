"""NFR-OSS-05 (ADR 0027): the README's MCP reference matches what the server exposes."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from textloom.core.services import Services
from textloom.server.app import build_server

README = Path(__file__).resolve().parents[2] / "README.md"


def _section(text: str, heading: str) -> str:
    start = text.index(f"### {heading}\n")
    end = text.find("\n## ", start)
    nxt = text.find("\n### ", start + 1)
    stops = [i for i in (end, nxt) if i != -1]
    return text[start : min(stops)] if stops else text[start:]


def _first_column(section: str) -> set[str]:
    return set(re.findall(r"^\| `([^`]+)` \|", section, flags=re.MULTILINE))


async def test_nfr_oss_05_readme_lists_every_tool_prompt_and_resource(services: Services) -> None:
    server: MCPServer[Any] = build_server(services)
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        prompts = {p.name for p in (await client.list_prompts()).prompts}
        templates = {
            str(r.uri_template) for r in (await client.list_resource_templates()).resource_templates
        }
    text = README.read_text(encoding="utf-8")
    assert _first_column(_section(text, "Tools")) == tools
    assert _first_column(_section(text, "Prompts")) == prompts
    assert _first_column(_section(text, "Resources")) == templates
