"""Preview extraction (§4.3 step 2, G10; ADR 0007, ADR 0018).

Two modes:

- ``lexical`` (default, immediate): the server parses up to N documents (or a passage) and
  finds the profile's lexical patterns. Results are returned, not persisted; only a preview
  record is stored so the guide knows calibration happened.
- ``pipeline``: the workspace's preset runs on up to N documents as a short worker task, so
  the server never imports torch (TC-12). The bounded result is kept on the preview record
  and read with ``get_preview``; no facts or candidates are written.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select

from textloom.core.profiles import profile_from_row
from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row
from textloom.documents import ParsedDocument
from textloom.errors import ConflictError, NotFoundError, TextloomError, ValidationError
from textloom.ontology.profile import Profile
from textloom.stages.parse import parse_bytes
from textloom.stages.parse_text import parse_text
from textloom.state.db import audit
from textloom.state.models import Document, Preview, Workspace, utcnow
from textloom.state.models import Profile as ProfileRow


def _alternation(keys: set[str], flags: int) -> re.Pattern[str] | None:
    if not keys:
        return None
    ordered = sorted(keys, key=lambda k: (-len(k), k))
    body = "|".join(re.escape(k) for k in ordered)
    return re.compile(rf"(?<![\w-])(?:{body})(?![\w-])", flags)


@dataclass(frozen=True)
class Matcher:
    """Finds the profile's patterns. Short labels and acronyms match with exact case."""

    regex: re.Pattern[str] | None
    exact: re.Pattern[str] | None
    owners: dict[str, list[str]]
    exact_owners: dict[str, list[str]]

    @classmethod
    def from_profile(cls, profile: Profile) -> Matcher:
        owners: dict[str, set[str]] = defaultdict(set)
        exact: dict[str, set[str]] = defaultdict(set)
        for concept in profile.body.concepts:
            for p in concept.patterns:
                if p.case_sensitive:
                    exact[p.text].add(concept.iri)
                else:
                    owners[p.lower].add(concept.iri)
        return cls(
            regex=_alternation(set(owners), re.IGNORECASE),
            exact=_alternation(set(exact), 0),
            owners={k: sorted(v) for k, v in owners.items()},
            exact_owners={k: sorted(v) for k, v in exact.items()},
        )

    def find(self, doc: ParsedDocument) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for unit in doc.units:
            hits: list[tuple[int, int, str, list[str]]] = []
            if self.regex is not None:
                for m in self.regex.finditer(unit.text):
                    key = re.sub(r"\s+", " ", m.group(0).lower())
                    hits.append((m.start(), m.end(), m.group(0), self.owners.get(key, [])))
            if self.exact is not None:
                for m in self.exact.finditer(unit.text):
                    hits.append(
                        (m.start(), m.end(), m.group(0), self.exact_owners.get(m.group(0), []))
                    )
            for s, e, surface, concepts in sorted(hits):
                start, end = unit.start + s, unit.start + e
                out.append(
                    {
                        "concepts": concepts,
                        "surface": surface,
                        "page": unit.page,
                        "section_path": unit.section_path,
                        "start": start,
                        "end": end,
                        "context": _context(doc.text, start, end),
                    }
                )
        return out


def _context(text: str, start: int, end: int, width: int = 80) -> str:
    lo, hi = max(0, start - width), min(len(text), end + width)
    return ("…" if lo else "") + text[lo:hi].replace("\n", " ") + ("…" if hi < len(text) else "")


async def preview_extraction(
    services: Services,
    workspace: str,
    *,
    limit: int = 3,
    uris: list[str] | None = None,
    passage: str | None = None,
    principal: str = "local",
) -> dict[str, Any]:
    limit = max(1, min(limit, 10))
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        profile = profile_from_row(row) if row is not None and row.status == "ok" else None
        if profile is None:
            raise ValidationError(
                "the workspace has no compiled ontology profile",
                hint="Fix the ontology source first: call load_ontology for this workspace.",
            )
        docs_q = select(Document).where(
            Document.corpus_id == ws.corpus_id, Document.state.in_(("registered", "parsed"))
        )
        if uris:
            docs_q = docs_q.where(Document.uri.in_(uris))
        docs = [
            (d.id, d.uri, d.media_type, d.sha256)
            for d in s.scalars(docs_q.order_by(Document.uri).limit(limit))
        ]
        ws_id, pipeline_hash = ws.id, ws.pipeline_hash
    if uris and not docs:
        raise NotFoundError(
            "none of these URIs is a registered document of the workspace",
            hint="Call list_documents to see the registered URIs.",
        )

    matcher = Matcher.from_profile(profile)
    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    if passage is not None:
        data = passage.encode("utf-8")
        doc = parse_text(
            data, uri="passage:", sha256=hashlib.sha256(data).hexdigest(), media_type="text/plain"
        )
        results.append(_doc_result(doc, matcher))
    else:
        for doc_id, uri, media_type, sha in docs:
            try:
                data = services.storage.read_bytes(uri)
                doc = parse_bytes(
                    data,
                    uri=uri,
                    sha256=sha or hashlib.sha256(data).hexdigest(),
                    media_type=media_type,
                    parsing=services.settings.file_config.parsing,
                    limits=services.parse_limits,
                    licences=services.settings.file_config.licences,
                )
            except TextloomError as exc:
                failures.append({"uri": uri, **exc.to_dict()})
                _mark(
                    services,
                    doc_id,
                    "failed" if exc.code != "needs_ocr" else "needs_ocr",
                    exc.message,
                )
                continue
            _mark(services, doc_id, "parsed", None, doc)
            results.append(_doc_result(doc, matcher))

    concept_counts: Counter[str] = Counter()
    for r in results:
        for m in r["mentions"]:
            for c in m["concepts"]:
                concept_counts[c] += 1
    labels = {c.iri: c.pref_label or c.iri for c in profile.body.concepts}
    summary = {
        "documents": len(results),
        "failed": len(failures),
        "mentions": sum(len(r["mentions"]) for r in results),
        "concepts_found": len(concept_counts),
        "concepts_total": len(profile.body.concepts),
        "ambiguous_mentions": sum(
            1 for r in results for m in r["mentions"] if len(m["concepts"]) > 1
        ),
        "top_concepts": [
            {"iri": iri, "label": labels.get(iri, iri), "mentions": n}
            for iri, n in sorted(concept_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ],
    }
    with services.db.session() as s:
        s.add(
            Preview(
                workspace_id=ws_id,
                profile_hash=profile.profile_hash,
                pipeline_hash=pipeline_hash,
                summary=summary,
            )
        )
        audit(s, principal, "preview_extraction", ws_id, documents=len(results))
    return {
        "summary": summary,
        "documents": results,
        "failures": failures,
        "profile_hash": profile.profile_hash,
    }


def _doc_result(doc: ParsedDocument, matcher: Matcher) -> dict[str, Any]:
    return {
        "uri": doc.uri,
        "sha256": doc.sha256,
        "parser": doc.parser,
        "pages": doc.pages,
        "language": doc.language,
        "units": len(doc.units),
        "mentions": matcher.find(doc),
    }


def _mark(
    services: Services,
    doc_id: int,
    state: str,
    error: str | None,
    doc: ParsedDocument | None = None,
) -> None:
    with services.db.session() as s:
        row = s.get(Document, doc_id)
        if row is None:
            return
        row.state, row.error = state, error
        if doc is not None:
            row.language, row.pages = doc.language, doc.pages


# ----------------------------------------------------------------- pipeline previews

MAX_FACTS_PER_DOC = 50
MAX_CANDIDATES_PER_DOC = 30
MAX_QUEUED_PER_WORKSPACE = 3


def plan_pipeline_preview(
    services: Services,
    workspace: str,
    *,
    limit: int = 3,
    uris: list[str] | None = None,
    passage: str | None = None,
) -> dict[str, Any]:
    """What a pipeline preview would do (first call of the two-call confirm)."""
    from textloom.core.jobs import _stage_models, pipeline_spec  # pyright: ignore[reportPrivateUsage]

    limit = max(1, min(limit, 10))
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        if row is None or row.status != "ok" or row.profile_hash is None:
            raise ValidationError(
                "the workspace has no compiled ontology profile",
                hint="Fix the ontology source first: call load_ontology for this workspace.",
            )
        queued = s.scalar(
            select(func.count())
            .select_from(Preview)
            .where(Preview.workspace_id == ws.id, Preview.status.in_(("queued", "running")))
        )
        if (queued or 0) >= MAX_QUEUED_PER_WORKSPACE:
            raise ConflictError(
                f"{queued} pipeline previews are already waiting for a worker",
                hint="Wait for them (get_preview) or check that a worker is running.",
            )
        docs: list[dict[str, Any]] = []
        if passage is None:
            q = select(Document).where(
                Document.corpus_id == ws.corpus_id, Document.state.in_(("registered", "parsed"))
            )
            if uris:
                q = q.where(Document.uri.in_(uris))
            docs = [
                {"id": d.id, "uri": d.uri, "media_type": d.media_type, "sha256": d.sha256}
                for d in s.scalars(q.order_by(Document.uri).limit(limit))
            ]
            if not docs:
                raise NotFoundError(
                    "no registered document matches",
                    hint="Call list_documents to see the registered URIs.",
                )
        spec = pipeline_spec(services, ws)
        return {
            "workspace_id": ws.id,
            "workspace": ws.name,
            "profile_id": row.id,
            "profile_hash": row.profile_hash,
            "pipeline_hash": ws.pipeline_hash,
            "preset": ws.preset,
            "documents": docs,
            "passage": passage,
            "spec": spec,
            "models": sorted(
                {m for st in spec["stages"] for m in _stage_models(st, spec.get("options"))}
            ),
            "llm": "low-confidence items only" if "adjudicator" in spec["stages"] else "none",
        }


def preview_fingerprint(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "profile_hash": plan["profile_hash"],
        "pipeline_hash": plan["pipeline_hash"],
        "documents": [d["sha256"] or d["uri"] for d in plan["documents"]],
        "passage": hashlib.sha256((plan["passage"] or "").encode()).hexdigest(),
    }


def queue_pipeline_preview(services: Services, plan: dict[str, Any], principal: str) -> int:
    with services.db.session() as s:
        row = Preview(
            workspace_id=plan["workspace_id"],
            profile_hash=plan["profile_hash"],
            pipeline_hash=plan["pipeline_hash"],
            mode="pipeline",
            status="queued",
            request={k: plan[k] for k in ("profile_id", "documents", "passage", "spec", "preset")},
            summary={},
        )
        s.add(row)
        s.flush()
        audit(s, principal, "preview_extraction", plan["workspace_id"], mode="pipeline")
        return row.id


def run_next_preview(services: Services, cache: Any) -> bool:
    """Worker side: run one queued pipeline preview. Returns False when none is queued."""
    from sqlalchemy import update

    from textloom.core.jobs import entity_namespace

    with services.db.session() as s:
        row = s.scalar(
            select(Preview).where(Preview.status == "queued").order_by(Preview.id).limit(1)
        )
        if row is None:
            return False
        res = s.execute(
            update(Preview)
            .where(Preview.id == row.id, Preview.status == "queued")
            .values(status="running", updated_at=utcnow())
        )
        if getattr(res, "rowcount", 0) != 1:
            return True
        preview_id, ws_id, req = row.id, row.workspace_id, dict(row.request)
        prow = s.get(ProfileRow, req["profile_id"])
        profile = profile_from_row(prow) if prow is not None else None
        shapes = prow.shapes_ttl if prow is not None else None
    if profile is None:
        _finish(services, preview_id, "failed", None, {}, "the profile is no longer available")
        return True
    try:
        spec_hash = hashlib.sha256(json.dumps(req["spec"], sort_keys=True).encode()).hexdigest()
        pipe = cache.get(f"preview:{spec_hash}", req["spec"])
        docs: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        if req.get("passage") is not None:
            data = str(req["passage"]).encode("utf-8")
            parsed = [
                parse_text(
                    data,
                    uri="passage:",
                    sha256=hashlib.sha256(data).hexdigest(),
                    media_type="text/plain",
                )
            ]
        else:
            parsed: list[ParsedDocument] = []
            for d in req["documents"]:
                try:
                    data = services.storage.read_bytes(d["uri"])
                    parsed.append(
                        parse_bytes(
                            data,
                            uri=d["uri"],
                            sha256=d["sha256"] or hashlib.sha256(data).hexdigest(),
                            media_type=d["media_type"],
                            parsing=services.settings.file_config.parsing,
                            limits=services.parse_limits,
                            licences=services.settings.file_config.licences,
                        )
                    )
                except TextloomError as exc:
                    failures.append({"uri": d["uri"], **exc.to_dict()})
        for doc in parsed:
            ctx = pipe.run(doc, profile, entity_namespace(ws_id), shapes)
            docs.append(_pipeline_doc_result(doc, ctx))
    except TextloomError as exc:
        _finish(services, preview_id, "failed", None, {}, exc.message)
        return True
    except Exception as exc:  # a crashing stage fails the preview, not the worker
        _finish(services, preview_id, "failed", None, {}, f"{type(exc).__name__}: {exc}"[:1000])
        return True
    by_status: Counter[str] = Counter()
    for d in docs:
        by_status.update(d["facts_by_status"])
    summary = {
        "documents": len(docs),
        "failed": len(failures),
        "mentions": sum(d["mentions"] for d in docs),
        "facts": sum(by_status.values()),
        "facts_by_status": dict(by_status),
        "candidates": sum(d["candidates"] for d in docs),
        "fallback_documents": [d["uri"] for d in docs if d["language_mode"] == "fallback"],
    }
    _finish(services, preview_id, "done", {"documents": docs, "failures": failures}, summary)
    return True


def _finish(
    services: Services,
    preview_id: int,
    status: str,
    result: dict[str, Any] | None,
    summary: dict[str, Any],
    error: str | None = None,
) -> None:
    from textloom import metrics

    metrics.WORKER.inc("textloom_previews_total", status=status)
    with services.db.session() as s:
        row = s.get(Preview, preview_id)
        if row is None:
            return
        row.status, row.result, row.summary, row.error = status, result, summary, error
        row.updated_at = utcnow()


def _pipeline_doc_result(doc: ParsedDocument, ctx: Any) -> dict[str, Any]:
    facts = sorted(ctx.facts, key=lambda f: (-f.confidence, f.id))
    occ = sorted(ctx.candidates, key=lambda o: (-o.score, o.kind, o.label))
    return {
        "uri": doc.uri,
        "language": doc.language,
        "language_mode": ctx.stats.get("language_mode", "pack"),
        "sentences": len(ctx.sentences),
        "mentions": len(ctx.mentions),
        "facts_by_status": dict(Counter(f.status for f in ctx.facts)),
        "facts": [
            {
                "subject": f.subject_label,
                "predicate": f.predicate,
                "object": f.object_label,
                "status": f.status,
                "confidence": f.confidence,
                "violated_rule": f.violated_rule,
                "page": f.evidence[0].page,
                "evidence": f.evidence[0].exact,
            }
            for f in facts[:MAX_FACTS_PER_DOC]
        ],
        "candidates": len(ctx.candidates),
        "top_candidates": [
            {"kind": o.kind, "label": o.label, "score": o.score}
            for o in occ[:MAX_CANDIDATES_PER_DOC]
        ],
        "notes": list(ctx.notes),
        "cpu_seconds": round(sum(ctx.timings.values()), 3),
    }


def get_preview(services: Services, workspace: str, preview_id: int | None) -> dict[str, Any]:
    """A preview record (the latest of the workspace when ``preview_id`` is None)."""
    with services.db.session() as s:
        ws: Workspace = get_workspace_row(s, workspace)
        q = select(Preview).where(Preview.workspace_id == ws.id)
        if preview_id is not None:
            q = q.where(Preview.id == preview_id)
        row = s.scalar(q.order_by(Preview.id.desc()).limit(1))
        if row is None:
            raise NotFoundError(
                "no preview found for this workspace",
                hint="Run preview_extraction first.",
            )
        active = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        active_hash = active.profile_hash if active is not None else None
        return {
            "preview": row.id,
            "mode": row.mode,
            "status": row.status,
            "profile_hash": row.profile_hash,
            "pipeline_hash": row.pipeline_hash,
            "current": (row.profile_hash, row.pipeline_hash) == (active_hash, ws.pipeline_hash),
            "summary": row.summary,
            "result": row.result,
            "error": row.error,
            "created_at": row.created_at.isoformat(),
        }
