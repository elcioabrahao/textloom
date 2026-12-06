"""Candidate review and the submission plan (FR-CAN-06, FR-OUT-03, FR-OUT-04).

Marks belong to the workspace and are keyed by the candidate's stable key, so they survive
new jobs. The latest mark per key wins. ``mark_candidates`` is for humans only (NFR-SEC-02).

The plan turns accepted, unsubmitted candidates into the Lakeloom operations verified in the
M2 plan:

- a new term, or a new child under a known parent -> ``propose_add_concepts`` term drafts
  (name normalised to Lakeloom's term-name pattern; definition empty; FR-CAN-05);
- a known child under a known parent -> ``propose_add_relation`` (``broader``);
- two known concepts associated -> ``propose_add_relation`` (``related``);
- a synonym of a known concept -> ``add_synonym`` appended with ``propose_change``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from textloom.candidates.model import Candidate
from textloom.core.profiles import profile_from_row
from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row
from textloom.errors import ForbiddenError, NotFoundError, ValidationError
from textloom.ontology.profile import Profile
from textloom.state.db import audit
from textloom.state.models import CandidateMark, CandidateRow, Job, Submission
from textloom.state.models import Profile as ProfileRow

_NAME_BAD = re.compile(r"[^A-Za-z0-9_ ]+")
TERMINAL = ("applied", "rejected", "discarded")


def lakeloom_name(label: str) -> str | None:
    """Lakeloom term names: letters, digits, spaces, underscores; start with a letter; <=128."""
    name = re.sub(r"\s+", " ", _NAME_BAD.sub(" ", label)).strip()
    name = re.sub(r"^[^A-Za-z]+", "", name)
    if not name or len(name) > 128:
        return None
    return name[0].upper() + name[1:]


def latest_job(s: Session, workspace_id: str) -> Job | None:
    return s.scalar(
        select(Job)
        .where(
            Job.workspace_id == workspace_id,
            Job.kind == "extract",
            Job.status.in_(("succeeded", "partial")),
        )
        .order_by(Job.created_at.desc())
    )


def current_marks(s: Session, workspace_id: str) -> dict[str, CandidateMark]:
    marks: dict[str, CandidateMark] = {}
    for m in s.scalars(
        select(CandidateMark)
        .where(CandidateMark.workspace_id == workspace_id)
        .order_by(CandidateMark.id)
    ):
        marks[m.key] = m
    return marks


def submitted_keys(s: Session, workspace_id: str) -> dict[str, Submission]:
    out: dict[str, Submission] = {}
    for sub in s.scalars(
        select(Submission)
        .where(Submission.workspace_id == workspace_id)
        .order_by(Submission.created_at)
    ):
        if sub.status == "discarded":
            continue
        for k in sub.keys:
            out[str(k)] = sub
    return out


def job_candidates(s: Session, job_id: str) -> list[Candidate]:
    rows = s.scalars(
        select(CandidateRow)
        .where(CandidateRow.job_id == job_id)
        .order_by(CandidateRow.kind, CandidateRow.confidence.desc(), CandidateRow.key)
    )
    return [Candidate.model_validate(r.payload) for r in rows]


def review_state(services: Services, workspace: str) -> dict[str, Any]:
    """Counts the guide needs: candidates by mark, accepted not yet submitted."""
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = latest_job(s, ws.id)
        if job is None:
            return {
                "job": None,
                "candidates": 0,
                "unmarked": 0,
                "accepted_unsubmitted": 0,
                "marks": {},
                "facts_pending": 0,
            }
        from textloom.core.delivery import pending_facts

        cands = job_candidates(s, job.id)
        marks = current_marks(s, ws.id)
        subs = submitted_keys(s, ws.id)
        by_mark: dict[str, int] = defaultdict(int)
        for c in cands:
            by_mark[marks[c.key].mark if c.key in marks else "unmarked"] += 1
        accepted = [c for c in cands if c.key in marks and marks[c.key].mark == "accepted"]
        return {
            "job": job.id,
            "candidates": len(cands),
            "unmarked": by_mark.get("unmarked", 0),
            "accepted_unsubmitted": sum(1 for c in accepted if c.key not in subs),
            "marks": dict(by_mark),
            "facts_pending": pending_facts(s, ws.id, job.id),
        }


def mark_candidates(
    services: Services, workspace: str, marks: list[dict[str, Any]], principal: str, human: bool
) -> dict[str, Any]:
    if not human:
        raise ForbiddenError(
            "review marks need a human principal",
            hint="An agent can list and explain candidates; a person must accept or reject.",
        )
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = latest_job(s, ws.id)
        if job is None:
            raise NotFoundError("no candidates yet", hint="Run an extraction job first.")
        known = {c.key for c in job_candidates(s, job.id)}
        done: list[str] = []
        for m in marks:
            key, mark = str(m.get("candidate", "")), str(m.get("mark", ""))
            reason = m.get("reason")
            if key not in known:
                raise NotFoundError(
                    f"no candidate {key!r} in the latest job", hint="Use ids from list_candidates."
                )
            if mark not in ("accepted", "rejected", "deferred"):
                raise ValidationError(
                    f"unknown mark {mark!r}", hint="Use accepted, rejected or deferred."
                )
            if mark == "rejected" and not (isinstance(reason, str) and reason.strip()):
                raise ValidationError(
                    "a rejection needs a reason (FR-CAN-06)",
                    hint="Ask the specialist why, in one sentence.",
                )
            s.add(
                CandidateMark(
                    workspace_id=ws.id,
                    key=key,
                    mark=mark,
                    reason=reason if isinstance(reason, str) else None,
                    principal=principal,
                )
            )
            done.append(key)
        audit(s, principal, "mark_candidates", ws.id, count=len(done))
        return {"workspace": ws.id, "marked": len(done)}


# ------------------------------------------------------------------------- submission plan


@dataclass
class Plan:
    model: str
    job_id: str
    terms: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    term_keys: list[list[str]] = field(default_factory=list[list[str]])
    relations: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    relation_keys: list[list[str]] = field(default_factory=list[list[str]])
    synonyms: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    synonym_keys: list[str] = field(default_factory=list[str])
    skipped: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    notes: dict[str, str] = field(default_factory=dict[str, str])

    @property
    def keys(self) -> list[str]:
        return sorted(
            {k for ks in [*self.term_keys, *self.relation_keys] for k in ks}
            | set(self.synonym_keys)
        )

    def summary(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "terms": len(self.terms),
            "relations": len(self.relations),
            "synonyms": len(self.synonyms),
            "skipped": self.skipped,
            "candidates": len(self.keys),
        }


def _ref(profile: Profile, iri: str | None) -> str | None:
    if iri is None:
        return None
    c = next((c for c in profile.body.concepts if c.iri == iri), None)
    if c is None:
        return iri
    return c.fqn or c.pref_label or iri


def provenance(workspace: str, job: str, cands: list[Candidate]) -> str:
    """FR-OUT-04: compact, machine-readable block for the proposal note (max 1000 chars)."""
    lines = [f"textloom: workspace={workspace} job={job} source_type=document"]
    for c in cands:
        ev = c.evidence[0] if c.evidence else None
        loc = (
            f"{ev.document}#sha256={ev.sha256[:16]};page={ev.page};chars={ev.start}-{ev.end}"
            if ev
            else "none"
        )
        lines.append(f"candidate={c.key} method={','.join(c.methods)} evidence={loc}")
    text = "\n".join(lines)
    if len(text) > 1000:
        text = text[:960].rsplit("\n", 1)[0] + f"\n... {len(cands)} candidates in total"
    return text


def build_plan(services: Services, workspace: str, model: str | None, batch_size: int = 50) -> Plan:
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = latest_job(s, ws.id)
        if job is None:
            raise NotFoundError("no candidates yet", hint="Run an extraction job first.")
        prow = s.get(ProfileRow, job.profile_id)
        profile = profile_from_row(prow) if prow else None
        if profile is None:
            raise ValidationError("the job has no profile", hint="Reload the ontology.")
        slug = model or _model_from_source(services, ws.ontology_source)
        if not slug:
            raise ValidationError(
                "which Lakeloom model should receive the proposals?",
                hint="Pass `model` (the Lakeloom model slug, e.g. cigars).",
            )
        marks = current_marks(s, ws.id)
        subs = submitted_keys(s, ws.id)
        accepted = [
            c
            for c in job_candidates(s, job.id)
            if c.key in marks and marks[c.key].mark == "accepted" and c.key not in subs
        ]
        plan = Plan(model=slug, job_id=job.id)
        terms: dict[str, tuple[dict[str, Any], list[Candidate]]] = {}
        for c in accepted:
            if c.kind in ("term", "broader") and c.concept is None:
                name = lakeloom_name(c.label)
                if name is None:
                    plan.skipped.append(
                        {
                            "candidate": c.key,
                            "reason": "name not allowed by "
                            "Lakeloom (letters, digits, spaces, underscores)",
                        }
                    )
                    continue
                draft, group = terms.setdefault(name.lower(), ({"name": name}, []))
                parent = (
                    _ref(profile, c.parent)
                    if c.parent and c.parent.startswith(("http", "urn:"))
                    else None
                )
                if parent and "broader" not in draft:
                    draft["broader"] = parent
                group.append(c)
            elif c.kind == "broader":
                plan.relations.append(
                    {
                        "source": _ref(profile, c.concept),
                        "target": _ref(profile, c.parent),
                        "relation": "broader",
                        "note": provenance(ws.id, job.id, [c]),
                    }
                )
                plan.relation_keys.append([c.key])
            elif c.kind == "related":
                plan.relations.append(
                    {
                        "source": _ref(profile, c.concept),
                        "target": _ref(profile, c.other),
                        "relation": "related",
                        "note": provenance(ws.id, job.id, [c]),
                    }
                )
                plan.relation_keys.append([c.key])
            elif c.kind == "synonym":
                plan.synonyms.append(
                    {
                        "op": "add_synonym",
                        "concept_fqn": _ref(profile, c.concept),
                        "synonym": c.label[:256],
                    }
                )
                plan.synonym_keys.append(c.key)
        items = sorted(terms.values(), key=lambda x: x[0]["name"])
        for i in range(0, len(items), batch_size):
            chunk = items[i : i + batch_size]
            plan.terms.append(
                {
                    "terms": [d for d, _g in chunk],
                    "note": provenance(ws.id, job.id, [c for _d, g in chunk for c in g]),
                }
            )
            plan.term_keys.append(sorted({c.key for _d, g in chunk for c in g}))
        return plan


def _model_from_source(services: Services, source: str) -> str | None:
    cfg = services.settings.file_config.ontology_source(source)
    return cfg.model if cfg is not None and cfg.kind == "lakeloom" else None
