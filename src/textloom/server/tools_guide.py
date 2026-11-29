"""Guide gathering and the ``get_next_steps`` tool (FR-GDE-01, -08, -10, ADR 0004).

Gathering only reads existing state; it never writes and never calls suggested tools. A state
source that cannot be read goes to ``unavailable`` and only its signals are skipped.
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, ToolAnnotations
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from textloom.core.corpora import document_counts
from textloom.core.next_steps import (
    CorpusState,
    GuideResult,
    OntologyState,
    SetupState,
    WorkspaceState,
    next_hint,
    next_steps,
)
from textloom.core.profiles import latest_profile_rows
from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row, list_workspaces
from textloom.ontology.loaders import describe_source
from textloom.server.auth import require_scope
from textloom.server.results import ok, typed_errors
from textloom.state.models import Corpus, Preview
from textloom.state.models import Profile as ProfileRow


def _ontology_state(services: Services, row: ProfileRow | None, source: str) -> OntologyState:
    desc = describe_source(source, services.settings)
    if row is None:
        return OntologyState(
            source=source, kind=desc["kind"], status="missing", model=desc.get("model")
        )
    return OntologyState(
        source=source,
        kind=desc["kind"],
        status="ok" if row.status == "ok" else "failed",
        error_code=row.error_code,
        error=row.error,
        profile_hash=row.profile_hash,
        quality=row.quality_json,
        model=desc.get("model"),
    )


def gather_setup(services: Services) -> tuple[SetupState, list[str]]:
    unavailable: list[str] = []
    cfg = services.settings.file_config
    try:
        with services.db.session() as s:
            loaded = [_ontology_state(services, r, r.source_name) for r in latest_profile_rows(s)]
            corpora = [
                CorpusState(
                    id=c.id,
                    name=c.name,
                    documents=document_counts(s, c.id),
                    access_errors=c.access_errors,
                )
                for c in s.scalars(select(Corpus).order_by(Corpus.created_at, Corpus.name))
            ]
        workspaces = list_workspaces(services)
    except SQLAlchemyError:
        unavailable.append("state_store")
        loaded, corpora, workspaces = [], [], []
    return (
        SetupState(
            workspaces=workspaces,
            configured_sources=[{"name": s.name, "kind": s.kind} for s in cfg.ontology_sources],
            loaded_sources=loaded,
            corpora=corpora,
            allowed_buckets=[b.uri for b in cfg.buckets],
        ),
        unavailable,
    )


def gather_workspace(services: Services, ref: str) -> WorkspaceState:
    with services.db.session() as s:
        ws = get_workspace_row(s, ref)
        corpus = s.get(Corpus, ws.corpus_id)
        row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        preview = s.scalar(
            select(Preview).where(Preview.workspace_id == ws.id).order_by(Preview.id.desc())
        )
        return WorkspaceState(
            id=ws.id,
            name=ws.name,
            preset=ws.preset,
            pipeline_hash=ws.pipeline_hash,
            corpus=None
            if corpus is None
            else CorpusState(
                id=corpus.id,
                name=corpus.name,
                documents=document_counts(s, corpus.id),
                access_errors=corpus.access_errors,
            ),
            ontology=_ontology_state(services, row, ws.ontology_source),
            last_preview_profile_hash=preview.profile_hash if preview else None,
            last_preview_pipeline_hash=preview.pipeline_hash if preview else None,
        )


GoalArg = Literal["auto", "setup", "extract", "review", "evaluate"]


def compute(
    services: Services, workspace: str | None, goal: GoalArg = "auto", limit: int | None = None
) -> GuideResult:
    setup, unavailable = gather_setup(services)
    ws = gather_workspace(services, workspace) if workspace else None
    return next_steps(
        ws,
        setup,
        goal=goal,
        limit=limit if limit is not None else services.settings.guide_max_steps,
        thresholds=services.settings.file_config.guide,
        unavailable=unavailable,
    )


def hint_after(services: Services, workspace: str | None) -> str:
    """The ``next`` line for a state-changing tool (FR-GDE-10)."""
    try:
        return next_hint(compute(services, workspace))
    except Exception:  # the hint must never break the tool that just succeeded
        return "next: call get_next_steps to see where things stand"


_STAGE_TEXT = {
    "setup": "Setting up: connect an ontology, point at documents, create a workspace.",
    "calibrate": "Calibrating: try the reading on a few documents before a full run.",
    "extract": "Ready to extract.",
    "review": "Reviewing results.",
    "submit": "Sending accepted proposals to Lakeloom.",
    "maintain": "Up to date; watching for new documents and ontology releases.",
}


def render(result: GuideResult) -> str:
    lines = [f"**Stage: {result.stage}** — {_STAGE_TEXT[result.stage]}"]
    if result.workspace:
        lines.insert(0, f"Workspace **{result.workspace}**")
    if result.steps:
        lines.append("")
        lines.append("Next steps (ask the user before calling any tool):")
        for i, s in enumerate(result.steps, 1):
            target = f"`{s.tool}`" if s.tool else "no tool"
            who = "" if s.actionable else f" — for the {s.who}, not actionable here"
            lines.append(f"{i}. **{s.title}** ({target}{who})  \n   {s.why}")
    else:
        lines.append("\nNothing to do right now.")
    ready = [d.title for d in result.deliverables if d.status != "unavailable"]
    if ready:
        lines.append("\nAlready available: " + "; ".join(ready) + ".")
    if result.workspaces:
        lines.append("\nWorkspaces: " + ", ".join(w["name"] for w in result.workspaces))
    if result.unavailable:
        lines.append("\nCould not read: " + ", ".join(result.unavailable))
    return "\n".join(lines)


def register(server: MCPServer[Any], services: Services) -> None:
    @server.tool(
        name="get_next_steps",
        title="What should I do next?",
        description=(
            "The guide. Returns the workspace's stage (setup, calibrate, extract, review, "
            "submit, maintain), up to `limit` ranked next steps in plain language, and which "
            "deliverables are already available. Each step names a tool and arguments: explain "
            "the step to the user and call the tool only after they agree. Read-only; never "
            "calls the tools it suggests. Without `workspace` it returns setup steps and the "
            "existing workspaces. `goal`: auto | setup | extract | review | evaluate."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    @typed_errors
    async def get_next_steps(
        workspace: str | None = None, goal: GoalArg = "auto", limit: int | None = None
    ) -> CallToolResult:
        require_scope("textloom:read")
        result = compute(services, workspace, goal, limit)
        return ok(render(result), result.model_dump(mode="json"))

    _ = get_next_steps
