"""MCP resources (REQUIREMENTS §7.2). M0: workspace status and compiled profile."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row, workspace_status
from textloom.state.models import Profile as ProfileRow


def register(server: MCPServer[Any], services: Services) -> None:
    @server.resource(
        "textloom://workspaces/{workspace_id}",
        name="workspace",
        description="Status of a workspace (JSON).",
        mime_type="application/json",
    )
    def workspace(workspace_id: str) -> str:
        return json.dumps(workspace_status(services, workspace_id), sort_keys=True)

    @server.resource(
        "textloom://workspaces/{workspace_id}/profile.json",
        name="workspace_profile",
        description="The compiled extraction profile of a workspace, with its quality report.",
        mime_type="application/json",
    )
    def workspace_profile(workspace_id: str) -> str:
        with services.db.session() as s:
            ws = get_workspace_row(s, workspace_id)
            row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
            if row is None or row.profile_json is None:
                return json.dumps(
                    {
                        "status": row.status if row else "missing",
                        "error": row.error if row else None,
                    }
                )
            return row.profile_json

    _ = (workspace, workspace_profile)
