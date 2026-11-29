"""Send accepted candidates to Lakeloom as draft proposals, and track them (FR-OUT-03..05).

Textloom acts as an agent principal: it creates drafts and, only when the user asked for it,
submits them for review. It never reviews (``LakeloomSession`` refuses ``review_proposal``).
Each proposal-creating call returns a draft. Synonyms of known concepts are appended to the
first draft with ``propose_change``, because Lakeloom has no tool that opens an empty draft;
with nothing else to anchor them, an open Textloom draft of the same model is reused.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from sqlalchemy import select

from textloom.core.review import TERMINAL, Plan
from textloom.core.services import Services, new_id
from textloom.core.workspaces import get_workspace_row
from textloom.errors import ValidationError
from textloom.outputs.lakeloom_client import (
    ClientFactory,
    LakeloomSession,
    http_client_factory,
    proposal_id_of,
)
from textloom.state.db import audit
from textloom.state.models import Submission, utcnow

MAX_CHANGE_OPS = 200


def _factory(services: Services, factory: ClientFactory | None) -> ClientFactory:
    return factory or http_client_factory(services.settings)


async def execute_plan(
    services: Services,
    workspace: str,
    plan: Plan,
    *,
    submit: bool,
    principal: str,
    factory: ClientFactory | None = None,
) -> dict[str, Any]:
    if not plan.keys:
        raise ValidationError(
            "there are no accepted candidates to send",
            hint="Review candidates first (review_candidates prompt).",
        )
    with services.db.session() as s:
        ws_id = get_workspace_row(s, workspace).id
        open_draft = s.scalar(
            select(Submission)
            .where(
                Submission.workspace_id == ws_id,
                Submission.model == plan.model,
                Submission.status == "draft",
            )
            .order_by(Submission.created_at.desc())
        )
        anchor_existing = open_draft.proposal_id if open_draft else None
    created: list[tuple[str, list[str], str]] = []  # (proposal id, keys, kind)
    tools = services.settings.file_config.lakeloom.tools
    async with _factory(services, factory)() as client:
        session = LakeloomSession(client, tools)
        await session.verify()
        for batch, keys in zip(plan.terms, plan.term_keys, strict=True):
            data = await session.call("propose_add_concepts", {"model": plan.model, **batch})
            created.append((proposal_id_of(data), keys, "terms"))
        for rel, keys in zip(plan.relations, plan.relation_keys, strict=True):
            data = await session.call("propose_add_relation", {"model": plan.model, **rel})
            created.append((proposal_id_of(data), keys, "relation"))
        if plan.synonyms:
            anchor = created[0][0] if created else anchor_existing
            if anchor is None:
                raise ValidationError(
                    "synonyms alone cannot open a Lakeloom draft",
                    hint="Accept at least one new term or relation in the same batch, or keep "
                    "an open Textloom draft for this model (Lakeloom follow-up: a tool that "
                    "opens a draft).",
                )
            for i in range(0, len(plan.synonyms), MAX_CHANGE_OPS):
                await session.call(
                    "propose_change",
                    {"proposal_id": anchor, "operations": plan.synonyms[i : i + MAX_CHANGE_OPS]},
                )
            created.append((anchor, list(plan.synonym_keys), "synonyms"))
        statuses: dict[str, str] = {}
        if submit:
            for pid in sorted({p for p, _k, _t in created}):
                data = await session.call("submit_proposal", {"proposal_id": pid})
                statuses[pid] = str(data.get("status") or "submitted")
    rows: list[dict[str, Any]] = []
    with services.db.session() as s:
        for pid, keys, kind in created:
            existing = s.scalar(
                select(Submission).where(
                    Submission.proposal_id == pid, Submission.workspace_id == ws_id
                )
            )
            if existing is not None:
                existing.keys = sorted({*map(str, existing.keys), *keys})
                existing.status = statuses.get(pid, existing.status)
                existing.updated_at = utcnow()
                continue
            s.add(
                Submission(
                    id=new_id("sub"),
                    workspace_id=ws_id,
                    job_id=plan.job_id,
                    model=plan.model,
                    proposal_id=pid,
                    status=statuses.get(pid, "draft"),
                    keys=sorted(keys),
                    detail={"kind": kind},
                )
            )
            rows.append(
                {
                    "proposal_id": pid,
                    "kind": kind,
                    "candidates": len(keys),
                    "status": statuses.get(pid, "draft"),
                }
            )
        audit(
            s,
            principal,
            "submit_to_lakeloom",
            ws_id,
            model=plan.model,
            proposals=[p for p, _k, _t in created],
            submitted=submit,
        )
    return {"model": plan.model, "proposals": rows, "submitted": submit, "skipped": plan.skipped}


async def refresh_submissions(
    services: Services,
    workspace: str,
    factory: ClientFactory | None = None,
    poll: Callable[[str], bool] | None = None,
) -> list[dict[str, Any]]:
    """Poll ``get_proposal`` for every submission not in a final state (FR-OUT-05)."""
    with services.db.session() as s:
        ws_id = get_workspace_row(s, workspace).id
        pending = [
            (x.id, x.proposal_id)
            for x in s.scalars(
                select(Submission).where(
                    Submission.workspace_id == ws_id, Submission.status.not_in(TERMINAL)
                )
            )
        ]
    updates: dict[str, tuple[str, dict[str, Any]]] = {}
    if pending:
        async with _factory(services, factory)() as client:
            session = LakeloomSession(client, services.settings.file_config.lakeloom.tools)
            for sid, pid in pending:
                if poll is not None and not poll(pid):
                    continue
                data = await session.call("get_proposal", {"proposal_id": pid})
                raw: object = data.get("proposal")
                nested = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
                status = str(data.get("status") or nested.get("status") or "draft")
                note = str(nested.get("review_note") or "")[:500]
                updates[sid] = (status, {"reviewer_note": note})
    with services.db.session() as s:
        out: list[dict[str, Any]] = []
        for x in s.scalars(
            select(Submission)
            .where(Submission.workspace_id == ws_id)
            .order_by(Submission.created_at)
        ):
            if x.id in updates:
                x.status = updates[x.id][0]
                x.detail = {**x.detail, **updates[x.id][1]}
                x.updated_at = utcnow()
            out.append(
                {
                    "proposal_id": x.proposal_id,
                    "model": x.model,
                    "status": x.status,
                    "candidates": len(x.keys),
                    "kind": x.detail.get("kind"),
                    "updated_at": x.updated_at.isoformat(),
                }
            )
        return out
