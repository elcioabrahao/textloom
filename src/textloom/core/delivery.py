"""Results without Lakeloom: fact decisions, local delivery of the reviewed vocabulary
(ADR 0029; FR-VAL-04, FR-OUT-08, FR-OUT-09).

- **Fact decisions.** A fact flagged ``needs_review`` waits for a person: ``accepted`` makes
  it valid, ``rejected`` (with a reason) drops it; a valid fact can be rejected too. The
  decision is kept by the stable fact id, so it survives new jobs, and exports apply it.
- **Local delivery.** Accepted candidates not yet delivered become an ontology patch (SKOS
  Turtle) written to an export destination; accepted synonyms can also be added to the
  workspace's local synonyms, so the next run already uses them. The delivery is recorded
  as a ``Submission`` with ``model == "local"`` and status ``applied``, which the review state
  counts as delivered, the same way as a Lakeloom proposal.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import fsspec  # pyright: ignore[reportMissingTypeStubs]
from sqlalchemy import select
from sqlalchemy.orm import Session

from textloom.candidates.model import Candidate
from textloom.config import ExportConfig
from textloom.core import review
from textloom.core.profiles import profile_from_row
from textloom.core.services import Services, new_id
from textloom.core.workspaces import get_workspace_row, update_workspace
from textloom.errors import ForbiddenError, NotFoundError, ValidationError
from textloom.outputs.patch import ontology_patch
from textloom.pipeline.model import Fact
from textloom.state.db import audit
from textloom.state.models import Document, FactMark, FactRow, Submission
from textloom.state.models import Profile as ProfileRow

FACT_MARKS = ("accepted", "rejected")
LOCAL_MODEL = "local"

# ----------------------------------------------------------------------- fact decisions


def current_fact_marks(s: Session, workspace_id: str) -> dict[str, FactMark]:
    marks: dict[str, FactMark] = {}
    for m in s.scalars(
        select(FactMark).where(FactMark.workspace_id == workspace_id).order_by(FactMark.id)
    ):
        marks[m.fact_id] = m
    return marks


def decided(fact: Fact, mark: FactMark | None) -> Fact:
    """The fact with the person's decision applied to its status."""
    if mark is None:
        return fact
    status = "valid" if mark.mark == "accepted" else "rejected"
    rule = fact.violated_rule
    if mark.mark == "rejected":
        rule = f"rejected by a reviewer: {mark.reason}" if mark.reason else rule
    return fact.model_copy(update={"status": status, "violated_rule": rule})


def pending_facts(s: Session, workspace_id: str, job_id: str) -> int:
    """Facts flagged ``needs_review`` in the job that nobody has decided on."""
    marks = current_fact_marks(s, workspace_id)
    ids = s.scalars(
        select(FactRow.fact_id).where(FactRow.job_id == job_id, FactRow.status == "needs_review")
    )
    return sum(1 for i in set(ids) if i not in marks)


def mark_facts(
    services: Services, workspace: str, marks: list[dict[str, Any]], principal: str, human: bool
) -> dict[str, Any]:
    if not human:
        raise ForbiddenError(
            "fact decisions need a human principal",
            hint="An agent can list facts and show their evidence; a person decides.",
        )
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = review.latest_job(s, ws.id)
        if job is None:
            raise NotFoundError("no facts yet", hint="Run an extraction job first.")
        known = set(s.scalars(select(FactRow.fact_id).where(FactRow.job_id == job.id)))
        done: list[str] = []
        for m in marks:
            fid, mark = str(m.get("fact", "")), str(m.get("mark", ""))
            reason = m.get("reason")
            if fid not in known:
                raise NotFoundError(
                    f"no fact {fid!r} in the latest job",
                    hint="Use the `id` of facts from list_facts.",
                )
            if mark not in FACT_MARKS:
                raise ValidationError(
                    f"unknown decision {mark!r}", hint="Use accepted or rejected."
                )
            if mark == "rejected" and not (isinstance(reason, str) and reason.strip()):
                raise ValidationError(
                    "a rejection needs a reason",
                    hint="Ask the specialist why, in one sentence.",
                )
            s.add(
                FactMark(
                    workspace_id=ws.id,
                    fact_id=fid,
                    mark=mark,
                    reason=reason if isinstance(reason, str) else None,
                    principal=principal,
                )
            )
            done.append(fid)
        audit(s, principal, "mark_facts", ws.id, count=len(done))
        s.flush()
        left = pending_facts(s, ws.id, job.id)
        return {"workspace": ws.id, "marked": len(done), "needs_review_left": left}


def facts_for_export(
    s: Session, workspace_id: str, job_id: str, statuses: tuple[str, ...]
) -> tuple[list[Fact], dict[str, str]]:
    """Facts of the job with decisions applied, filtered by status; and the decisions."""
    from textloom.core.jobs import job_facts

    marks = current_fact_marks(s, workspace_id)
    facts = [decided(f, marks.get(f.id)) for f in job_facts(s, job_id)]
    decisions = {f.id: marks[f.id].mark for f in facts if f.id in marks}
    return [f for f in facts if f.status in statuses], decisions


# ----------------------------------------------------------------------- local delivery


@dataclass
class LocalPlan:
    workspace_id: str
    job_id: str
    candidates: list[Candidate] = field(default_factory=list[Candidate])
    synonyms: dict[str, list[str]] = field(default_factory=dict[str, list[str]])

    @property
    def keys(self) -> list[str]:
        return sorted(c.key for c in self.candidates)

    def summary(self) -> dict[str, Any]:
        by_kind: dict[str, int] = defaultdict(int)
        for c in self.candidates:
            by_kind[c.kind] += 1
        return {
            "candidates": len(self.candidates),
            "by_kind": dict(sorted(by_kind.items())),
            "synonyms": sum(len(v) for v in self.synonyms.values()),
        }


def destination(services: Services, name: str) -> ExportConfig:
    dests = services.settings.export_destinations()
    dest = next((d for d in dests if d.name == name), None)
    if dest is None:
        raise NotFoundError(
            f"no export destination {name!r}",
            hint=f"Destinations: {[d.name for d in dests]} (the operator adds more).",
        )
    return dest


def target_uri(dest: ExportConfig, workspace_id: str, name: str) -> str:
    return f"{dest.uri.rstrip('/')}/{workspace_id}/{name}"


def write_text(target: str, payload: str) -> None:
    opened: Any = fsspec.open(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        target, "w", encoding="utf-8", auto_mkdir=True
    )
    with opened as fh:  # pyright: ignore[reportUnknownVariableType]
        fh.write(payload)  # pyright: ignore[reportUnknownMemberType]


def build_local_plan(services: Services, workspace: str) -> LocalPlan:
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = review.latest_job(s, ws.id)
        if job is None:
            raise NotFoundError("no candidates yet", hint="Run an extraction job first.")
        marks = review.current_marks(s, ws.id)
        delivered = review.submitted_keys(s, ws.id)
        plan = LocalPlan(workspace_id=ws.id, job_id=job.id)
        for c in review.job_candidates(s, job.id):
            if c.key in marks and marks[c.key].mark == "accepted" and c.key not in delivered:
                plan.candidates.append(c)
                if c.kind == "synonym" and c.concept:
                    plan.synonyms.setdefault(c.concept, []).append(c.label)
        return plan


async def deliver_locally(
    services: Services,
    workspace: str,
    plan: LocalPlan,
    *,
    dest: ExportConfig,
    apply_synonyms: bool,
    principal: str,
) -> dict[str, Any]:
    """Write the patch, optionally apply synonyms, and record the delivery."""
    if not plan.candidates:
        raise ValidationError(
            "there are no accepted candidates waiting to be delivered",
            hint="Review candidates first (review_candidates prompt).",
        )
    from textloom.core.jobs import entity_namespace

    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        prow = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        profile = profile_from_row(prow) if prow else None
        if profile is None:
            raise ValidationError("the workspace has no compiled ontology", hint="load_ontology.")
        docs = {c.evidence[0].document for c in plan.candidates if c.evidence}
        languages = {
            d.uri: d.language
            for d in s.scalars(select(Document).where(Document.uri.in_(docs)))
            if d.language
        }
        overrides = ws.overrides.get("ontology", {})
    graph, counts = ontology_patch(
        plan.candidates,
        profile,
        workspace=plan.workspace_id,
        job_id=plan.job_id,
        fallback_namespace=entity_namespace(plan.workspace_id).replace(":entity/", ":term/"),
        languages=languages,
    )
    target = target_uri(dest, plan.workspace_id, f"{plan.job_id}-ontology-patch.ttl")
    write_text(target, graph.serialize(format="turtle"))
    applied = 0
    if apply_synonyms and plan.synonyms:
        merged: dict[str, list[str]] = {
            k: list(v) for k, v in dict(overrides.get("local_synonyms", {})).items()
        }
        for concept, labels in plan.synonyms.items():
            have = merged.setdefault(concept, [])
            for label in labels:
                if label not in have:
                    have.append(label)
                    applied += 1
        updated = await update_workspace(
            services, workspace, overrides={"local_synonyms": merged}, principal=principal
        )
        profile_changed = bool(updated.get("profile", {}).get("changed"))
    else:
        profile_changed = False
    with services.db.session() as s:
        s.add(
            Submission(
                id=new_id("sub"),
                workspace_id=plan.workspace_id,
                job_id=plan.job_id,
                model=LOCAL_MODEL,
                proposal_id=f"local:{plan.job_id}:{new_id('patch')}",
                status="applied",
                keys=plan.keys,
                detail={
                    "kind": "local",
                    "patch": target,
                    "by_kind": counts,
                    "synonyms_applied": applied,
                },
            )
        )
        audit(
            s,
            principal,
            "deliver_candidates_locally",
            plan.workspace_id,
            patch=target,
            candidates=len(plan.keys),
            synonyms_applied=applied,
        )
    return {
        "target": target,
        "candidates": len(plan.keys),
        "by_kind": counts,
        "synonyms_applied": applied,
        "profile_changed": profile_changed,
    }
