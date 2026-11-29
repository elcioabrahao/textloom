"""MCP resources (REQUIREMENTS §7.2). M0: workspace status and compiled profile."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row, workspace_status
from textloom.errors import NotFoundError
from textloom.state.models import Job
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

    @server.resource(
        "textloom://jobs/{job_id}/report.md",
        name="job_report",
        description="Report of an extraction job (Markdown).",
        mime_type="text/markdown",
    )
    def job_report(job_id: str) -> str:
        from textloom.server.tools_jobs import report_markdown

        with services.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise NotFoundError(f"no job {job_id!r}", hint="get_workspace lists jobs.")
            return report_markdown(job)

    @server.resource(
        "textloom://jobs/{job_id}/facts.ttl",
        name="job_facts",
        description="Valid facts of a job with provenance and evidence (Turtle).",
        mime_type="text/turtle",
    )
    def job_facts_ttl(job_id: str) -> str:
        from textloom.core.jobs import job_facts, models_for_job
        from textloom.outputs.rdf import facts_graph, to_turtle

        with services.db.session() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise NotFoundError(f"no job {job_id!r}", hint="get_workspace lists jobs.")
            facts = job_facts(s, job_id)
        return to_turtle(
            facts_graph(
                facts,
                job_id=job.id,
                workspace=job.workspace_id,
                profile_hash=job.profile_hash,
                models=models_for_job(job, services),
            )
        )

    _ = (workspace, workspace_profile, job_report, job_facts_ttl)
