"""Workspaces (FR-WS-01, FR-WS-02, FR-WS-03, FR-ONT-05)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from textloom.core.corpora import document_counts, get_corpus
from textloom.core.profiles import load_and_compile
from textloom.core.services import Services, new_id
from textloom.errors import ConflictError, NotFoundError, ValidationError
from textloom.ontology.profile import Overrides
from textloom.pipeline.presets import DEFAULT_PRESET, get_preset
from textloom.state.db import audit
from textloom.state.models import Job, Preview, Workspace, utcnow
from textloom.state.models import Profile as ProfileRow


def get_workspace_row(session: Session, ref: str) -> Workspace:
    ws = session.get(Workspace, ref) or session.scalar(
        select(Workspace).where(Workspace.name == ref)
    )
    if ws is None:
        raise NotFoundError(
            f"no workspace {ref!r}",
            hint="Call list_workspaces, or get_next_steps without a workspace to set one up.",
        )
    return ws


#: Workspace options (``update_workspace(options=...)``) and their allowed values.
#: The first three change what the pipeline does and are part of the pipeline hash.
WORKSPACE_OPTIONS: dict[str, tuple[Any, ...]] = {
    "domain_range": ("strict", "soft"),  # ADR 0022
    "adjudicate_pairs": ("candidates", "typed"),  # ADR 0024
    "label_language": ("text", "english"),  # ADR 0028
    "multilingual": (True, False),  # the user's answer to the guide's language question
    "detect_languages_first": (True, False),  # survey languages before extracting
    "deliver_to": ("lakeloom", "local"),  # the user's answer to the delivery question (ADR 0029)
}
PIPELINE_OPTIONS = ("domain_range", "adjudicate_pairs", "label_language")


def pipeline_options(overrides: dict[str, Any]) -> dict[str, Any]:
    opts = overrides.get("options", {})
    return {k: opts[k] for k in PIPELINE_OPTIONS if k in opts}


def _pipeline_hash(
    services: Services,
    preset: str,
    overrides: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> str:
    cfg = get_preset(preset, adjudicator_configured=bool(services.settings.adjudicator_provider))
    payload: dict[str, Any] = {"thresholds": overrides.get("thresholds", {})}
    if options:
        payload["options"] = options
    return cfg.config_hash(payload)


async def create_workspace(
    services: Services,
    name: str,
    corpus: str,
    ontology_source: str,
    preset: str = DEFAULT_PRESET,
    principal: str = "local",
) -> str:
    if not name.strip():
        raise ValidationError("the workspace needs a name", hint="Give it a short name.")
    pipeline_hash = _pipeline_hash(services, preset, {})
    # Validate the source reference before writing anything.
    services.loader(ontology_source)
    with services.db.session() as s:
        if s.scalar(select(Workspace).where(Workspace.name == name)) is not None:
            raise ConflictError(
                f"a workspace named {name!r} already exists",
                hint="Use get_workspace or update_workspace, or choose another name.",
            )
        corpus_row = get_corpus(s, corpus)
        ws = Workspace(
            id=new_id("ws"),
            name=name,
            corpus_id=corpus_row.id,
            ontology_source=ontology_source,
            preset=preset,
            overrides={},
            pipeline_hash=pipeline_hash,
        )
        s.add(ws)
        audit(
            s,
            principal,
            "create_workspace",
            ws.id,
            name=name,
            corpus=corpus_row.id,
            ontology_source=ontology_source,
            preset=preset,
        )
        ws_id = ws.id
    await load_ontology_for_workspace(services, ws_id, principal)
    return ws_id


async def load_ontology_for_workspace(
    services: Services, ref: str, principal: str
) -> dict[str, Any]:
    with services.db.session() as s:
        ws = get_workspace_row(s, ref)
        ws_id, source = ws.id, ws.ontology_source
        overrides = Overrides.model_validate(ws.overrides.get("ontology", {}))
        old_profile_id = ws.active_profile_id
        old_row = s.get(ProfileRow, old_profile_id) if old_profile_id else None
        old_hash = old_row.profile_hash if old_row else None
    result = await load_and_compile(services, source, overrides, principal)
    with services.db.session() as s:
        ws = get_workspace_row(s, ws_id)
        ws.active_profile_id = result.row_id
        new_hash = result.profile.profile_hash if result.profile else None
        changed = new_hash != old_hash
        if changed:
            ws.profile_changed_at = utcnow()
    return {
        "ok": result.ok,
        "profile_hash": new_hash,
        "changed": changed,
        "error": result.error.to_dict() if result.error else None,
        "quality": result.profile.quality.summary() if result.profile else None,
    }


_ONTOLOGY_OVERRIDE_KEYS = ("thresholds", "excluded_classes", "local_synonyms", "stop_terms")


async def update_workspace(
    services: Services,
    ref: str,
    *,
    preset: str | None = None,
    overrides: dict[str, Any] | None = None,
    options: dict[str, Any] | None = None,
    principal: str = "local",
) -> dict[str, Any]:
    recompile = False
    with services.db.session() as s:
        ws = get_workspace_row(s, ref)
        changes: dict[str, Any] = {}
        new_overrides = dict(ws.overrides)
        if overrides is not None:
            unknown = sorted(set(overrides) - set(_ONTOLOGY_OVERRIDE_KEYS))
            if unknown:
                raise ValidationError(
                    f"unknown override keys {unknown}",
                    hint=f"Allowed keys: {list(_ONTOLOGY_OVERRIDE_KEYS)}.",
                )
            merged = Overrides.model_validate({**new_overrides.get("ontology", {}), **overrides})
            new_overrides["ontology"] = merged.model_dump(mode="json")
            recompile = new_overrides != ws.overrides
            changes["overrides"] = overrides
        if options is not None:
            for key, value in options.items():
                allowed = WORKSPACE_OPTIONS.get(key)
                if allowed is None:
                    raise ValidationError(
                        f"unknown workspace option {key!r}",
                        hint=f"Allowed options: {sorted(WORKSPACE_OPTIONS)}.",
                    )
                if value is not None and value not in allowed:
                    raise ValidationError(
                        f"option {key!r} cannot be {value!r}",
                        hint=f"Use one of {list(allowed)}, or null to reset it.",
                    )
            merged_opts = {**new_overrides.get("options", {}), **options}
            new_overrides["options"] = {k: v for k, v in merged_opts.items() if v is not None}
            changes["options"] = options
        new_preset = preset or ws.preset
        pipeline_hash = _pipeline_hash(
            services,
            new_preset,
            new_overrides.get("ontology", {}),
            pipeline_options(new_overrides),
        )
        if pipeline_hash != ws.pipeline_hash:
            ws.pipeline_hash = pipeline_hash
            ws.pipeline_changed_at = utcnow()
            changes["preset"] = new_preset
        ws.preset = new_preset
        ws.overrides = new_overrides
        audit(s, principal, "update_workspace", ws.id, **changes)
        ws_id = ws.id
    result: dict[str, Any] = {"workspace": ws_id, "changed": sorted(changes)}
    if recompile:
        result["profile"] = await load_ontology_for_workspace(services, ws_id, principal)
    return result


def workspace_status(services: Services, ref: str) -> dict[str, Any]:
    """FR-WS-03: a compact status."""
    with services.db.session() as s:
        ws = get_workspace_row(s, ref)
        corpus = get_corpus(s, ws.corpus_id)
        profile = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        preview = s.scalar(
            select(Preview).where(Preview.workspace_id == ws.id).order_by(Preview.id.desc())
        )
        return {
            "id": ws.id,
            "name": ws.name,
            "preset": ws.preset,
            "overrides": ws.overrides.get("ontology", {}),
            "options": ws.overrides.get("options", {}),
            "corpus": {
                "id": corpus.id,
                "name": corpus.name,
                "uris": corpus.uris,
                "documents": document_counts(s, corpus.id),
                "refreshed_at": corpus.refreshed_at.isoformat() if corpus.refreshed_at else None,
                "access_errors": corpus.access_errors,
            },
            "ontology_source": ws.ontology_source,
            "profile": None
            if profile is None
            else {
                "status": profile.status,
                "hash": profile.profile_hash,
                "release": profile.release,
                "error": profile.error,
                "quality": profile.quality_json,
            },
            "last_preview": None
            if preview is None
            else {"at": preview.created_at.isoformat(), "summary": preview.summary},
            "jobs": [
                {
                    "id": j.id,
                    "status": j.status,
                    "created_at": j.created_at.isoformat(),
                    "counts": j.counts,
                }
                for j in s.scalars(
                    select(Job)
                    .where(Job.workspace_id == ws.id)
                    .order_by(Job.created_at.desc())
                    .limit(5)
                )
            ],
            "review": {},
            "submissions": [],
        }


def list_workspaces(services: Services) -> list[dict[str, Any]]:
    with services.db.session() as s:
        rows = list(s.scalars(select(Workspace).order_by(Workspace.name)))
        return [
            {
                "id": w.id,
                "name": w.name,
                "preset": w.preset,
                "ontology_source": w.ontology_source,
                "corpus_id": w.corpus_id,
            }
            for w in rows
        ]
