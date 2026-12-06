"""Guide gathering and the ``get_next_steps`` tool (FR-GDE-01, -08, -10, ADR 0004).

Gathering only reads existing state; it never writes and never calls suggested tools. A state
source that cannot be read goes to ``unavailable`` and only its signals are skipped.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal, cast

from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, ToolAnnotations
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from textloom.core.corpora import document_counts
from textloom.core.next_steps import (
    BenchmarkState,
    CorpusState,
    GuideResult,
    JobState,
    LanguageState,
    OntologyState,
    ReviewState,
    SetupState,
    SubmissionState,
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
from textloom.state.models import (
    AuditEntry,
    BenchmarkRun,
    Corpus,
    Document,
    Job,
    JobDocument,
    Preview,
    Submission,
    utcnow,
)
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
            default_preset=cfg.default_preset,
        ),
        unavailable,
    )


def _job_state(job: Job | None, s: Any) -> JobState | None:
    if job is None:
        return None
    items = list(s.scalars(select(JobDocument.state).where(JobDocument.job_id == job.id)))
    r = job.report or {}
    return JobState(
        id=job.id,
        status=job.status,
        profile_hash=job.profile_hash,
        pipeline_hash=job.pipeline_hash,
        documents=len(items),
        failed=sum(1 for st in items if st == "failed"),
        facts=dict(r.get("facts_by_status", {})),
        documents_without_facts=int(r.get("documents_without_facts_count", 0)),
        facts_by_predicate=dict(r.get("facts_by_predicate", {})),
        rejected_by_predicate=dict(r.get("rejected_by_predicate", {})),
        rejected_by_rule=dict(r.get("rejected_by_rule", {})),
        classes_with_facts=len(r.get("coverage_by_class", {})),
    )


def _benchmark_state(services: Services, preset: str, s: Any) -> BenchmarkState:
    from textloom.pipeline.presets import PRESETS

    cfg = PRESETS.get(preset)
    if cfg is None:
        return BenchmarkState()
    config_hash = cfg.config_hash()
    runs = list(
        s.scalars(
            select(BenchmarkRun)
            .where(BenchmarkRun.config_hash == config_hash, BenchmarkRun.status == "succeeded")
            .order_by(BenchmarkRun.created_at.desc())
            .limit(2)
        )
    )
    regression: dict[str, Any] | None = None
    if len(runs) == 2 and runs[0].subset == runs[1].subset:
        new, old = (r.metrics.get("f1", 0.0) for r in runs)
        regression = {
            "drop": round(old - new, 4),
            "args": {"run_a": runs[1].id, "run_b": runs[0].id},
        }
    return BenchmarkState(runs_for_config=len(runs), regression=regression)


def gather_workspace(services: Services, ref: str) -> WorkspaceState:
    with services.db.session() as s:
        ws = get_workspace_row(s, ref)
        corpus = s.get(Corpus, ws.corpus_id)
        row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        preview = s.scalar(
            select(Preview)
            .where(Preview.workspace_id == ws.id, Preview.status == "done")
            .order_by(Preview.id.desc())
        )
        active = s.scalar(
            select(Job)
            .where(
                Job.workspace_id == ws.id,
                Job.kind == "extract",
                Job.status.in_(("queued", "running")),
            )
            .order_by(Job.created_at.desc())
        )
        last = s.scalar(
            select(Job)
            .where(
                Job.workspace_id == ws.id,
                Job.kind == "extract",
                Job.status.in_(("succeeded", "partial", "failed")),
            )
            .order_by(Job.created_at.desc())
        )
        changed = 0
        if last is not None and corpus is not None:
            in_last = set(
                s.scalars(select(JobDocument.document_id).where(JobDocument.job_id == last.id))
            )
            for d in s.scalars(
                select(Document).where(
                    Document.corpus_id == corpus.id, Document.state.in_(("registered", "parsed"))
                )
            ):
                if d.id not in in_last or (
                    d.change in ("added", "changed")
                    and _aware(d.updated_at) > _aware(last.created_at)
                ):
                    changed += 1
        hours = None
        if corpus is not None and corpus.refreshed_at is not None:
            hours = (utcnow() - _aware(corpus.refreshed_at)).total_seconds() / 3600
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
            active_job=_job_state(active, s),
            last_job=_job_state(last, s),
            changed_documents=changed,
            hours_since_refresh=hours,
            benchmark=_benchmark_state(services, ws.preset, s),
            review=_review_state(services, ws.id),
            submissions=[
                SubmissionState(
                    proposal_id=x.proposal_id,
                    status=x.status,
                    candidates=len(x.keys),
                    model=x.model,
                    applied_after_load=(
                        x.status == "applied"
                        and x.model != "local"
                        and row is not None
                        and _aware(x.updated_at) > _aware(row.created_at)
                    ),
                )
                for x in s.scalars(
                    select(Submission)
                    .where(Submission.workspace_id == ws.id)
                    .order_by(Submission.created_at)
                )
            ],
            lakeloom_model=_lakeloom_model(services, ws.ontology_source),
            release=row.release if row else None,
            latest_release=row.latest_release if row else None,
            languages=_language_state(s, ws, corpus, row),
            deliver_to=ws.overrides.get("options", {}).get("deliver_to"),
            lakeloom_available=services.settings.lakeloom_configured,
            exported_jobs=_exported_jobs(s, ws.id),
        )


def _exported_jobs(s: Any, ws_id: str) -> list[str]:
    """Jobs whose facts were exported (audit log of export_results; ADR 0029)."""
    out: list[str] = []
    for e in s.scalars(
        select(AuditEntry)
        .where(AuditEntry.action == "export_results")
        .order_by(AuditEntry.id.desc())
        .limit(200)
    ):
        d = cast(dict[str, Any], e.details or {})
        if d.get("workspace") == ws_id and d.get("what") == "facts" and d.get("job"):
            job = str(d["job"])
            if job not in out:
                out.append(job)
    return out


def _language_state(s: Any, ws: Any, corpus: Any, row: Any) -> LanguageState:
    """Languages of the corpus documents, the user's answers and label coverage (G15)."""
    from textloom.core.profiles import profile_from_row
    from textloom.languages import get_pack

    opts = ws.overrides.get("options", {})
    by_lang: dict[str, int] = {}
    undetected = mixed = 0
    if corpus is not None:
        for d in s.scalars(
            select(Document).where(
                Document.corpus_id == corpus.id, Document.state.in_(("registered", "parsed"))
            )
        ):
            if d.state == "registered":
                undetected += 1
                continue
            lang = d.language or "unknown"
            by_lang[lang] = by_lang.get(lang, 0) + 1
            shares = sorted(cast(dict[str, float], d.languages or {}).values(), reverse=True)
            if len(shares) > 1 and shares[1] >= 0.1:
                mixed += 1
    survey = s.scalar(
        select(Job.id).where(
            Job.workspace_id == ws.id, Job.kind == "survey", Job.status.in_(("queued", "running"))
        )
    )
    coverage: dict[str, float] = {}
    profile = profile_from_row(row) if row is not None and row.status == "ok" else None
    if profile is not None:
        concepts = profile.body.concepts
        for lang in by_lang:
            if lang == "unknown" or not concepts:
                continue
            tags = {lang, ""} if lang == "en" else {lang}
            have = sum(
                1
                for c in concepts
                if any(k.split("-")[0] in tags for k in (*c.labels, *c.alt_labels))
            )
            coverage[lang] = round(have / len(concepts), 4)
    return LanguageState(
        multilingual=opts.get("multilingual"),
        detect_languages_first=opts.get("detect_languages_first"),
        documents_by_language=dict(sorted(by_lang.items(), key=lambda kv: (-kv[1], kv[0]))),
        undetected_documents=undetected,
        mixed_documents=mixed,
        survey_job=survey,
        fallback_languages=sorted(
            lang for lang in by_lang if lang != "unknown" and get_pack(lang).fallback
        ),
        label_coverage=coverage,
    )


def _review_state(services: Services, ws_id: str) -> ReviewState:
    from textloom.core.review import review_state

    r = review_state(services, ws_id)
    return ReviewState(
        candidates=r["candidates"],
        unmarked=r["unmarked"],
        accepted_unsubmitted=r["accepted_unsubmitted"],
        marks=r["marks"],
        facts_pending=r.get("facts_pending"),
    )


def _lakeloom_model(services: Services, source: str) -> str | None:
    cfg = services.settings.file_config
    src = cfg.ontology_source(source)
    if src is not None and src.kind == "lakeloom":
        return src.model
    return cfg.lakeloom.default_model


def _aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; they are stored as UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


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
