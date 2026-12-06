"""Extraction jobs: plan, create, lease, process, finalise (FR-EXT-09, FR-EXT-10, NFR-DEP-04).

- A job freezes the workspace's profile, pipeline configuration and corpus snapshot.
- Each document is a work item. Workers lease items through a conditional ``UPDATE`` that
  works on SQLite and PostgreSQL. An expired lease (crashed worker) is taken over. A failure
  in one document never touches the others.
- A document whose content hash, profile hash and pipeline hash match a finished item of an
  earlier job is **reused**: its facts are copied and it is not processed again (FR-DOC-04).
- When the last item finishes, the job gets its status and a pre-aggregated report, which is
  what the guide reads (NFR-PERF-02).
"""

from __future__ import annotations

import os
import socket
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from textloom import metrics, tracing
from textloom.candidates.aggregate import CorpusStats, aggregate
from textloom.candidates.model import Candidate, Occurrence
from textloom.core.profiles import profile_from_row
from textloom.core.services import Services, new_id
from textloom.core.workspaces import get_workspace_row
from textloom.errors import ConflictError, NotFoundError, TextloomError, ValidationError
from textloom.models_registry import registry_report
from textloom.pipeline.model import Fact
from textloom.pipeline.presets import get_preset
from textloom.state.db import audit
from textloom.state.models import (
    CandidateOccurrenceRow,
    CandidateRow,
    Corpus,
    Document,
    FactRow,
    Job,
    JobDocument,
    Workspace,
    utcnow,
)
from textloom.state.models import Profile as ProfileRow

ACTIVE = ("queued", "running")
_SECONDS = {"text/plain": 0.3, "text/markdown": 0.3}
LEASE_SECONDS = 300
MAX_ATTEMPTS = 2


@dataclass
class Plan:
    workspace_id: str
    profile_row_id: int
    profile_hash: str
    pipeline_hash: str
    preset: str
    snapshot_hash: str | None
    pipeline: dict[str, Any]
    to_process: list[tuple[int, str, str | None, str]]  # (doc id, uri, sha, media type)
    reusable: dict[int, int]  # doc id -> previous job_document id
    estimate: dict[str, Any]
    kind: str = "extract"  # or "survey": parse only, to learn the documents' languages

    def fingerprint(self) -> dict[str, Any]:
        return {
            "profile": self.profile_hash,
            "pipeline": self.pipeline_hash,
            "kind": self.kind,
            "snapshot": self.snapshot_hash,
            "docs": [(d, s) for d, _u, s, _m in self.to_process],
        }


def entity_namespace(workspace_id: str) -> str:
    return f"urn:textloom:{workspace_id}:entity/"


#: The pipeline of a language survey: parse only (language identification happens there).
SURVEY_PIPELINE: dict[str, Any] = {"stages": [], "thresholds": {}, "options": {}}


def plan_job(
    services: Services,
    workspace: str,
    *,
    only_failed: bool = False,
    uris: list[str] | None = None,
    kind: str = "extract",
) -> Plan:
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        if any(s.scalars(select(Job.id).where(Job.workspace_id == ws.id, Job.status.in_(ACTIVE)))):
            raise ConflictError(
                "a job is already queued or running for this workspace",
                hint="Wait for it (get_job) or cancel it (cancel_job) before starting another.",
            )
        row = s.get(ProfileRow, ws.active_profile_id) if ws.active_profile_id else None
        if row is None or row.status != "ok" or row.profile_hash is None:
            raise ValidationError(
                "the workspace has no compiled ontology profile",
                hint="Load the ontology first (load_ontology); get_next_steps explains why.",
            )
        preset = get_preset(
            ws.preset, adjudicator_configured=bool(services.settings.adjudicator_provider)
        )
        corpus = s.get(Corpus, ws.corpus_id)
        assert corpus is not None
        states = ("failed",) if only_failed else ("registered", "parsed")
        q = select(Document).where(Document.corpus_id == corpus.id, Document.state.in_(states))
        if uris:
            q = q.where(Document.uri.in_(uris))
        docs = list(s.scalars(q.order_by(Document.uri)))
        if not docs:
            raise ValidationError(
                "there are no documents to process"
                + (" that failed before" if only_failed else ""),
                hint="Refresh the corpus (refresh_corpus) or check list_documents.",
            )
        reusable: dict[int, int] = {}
        for d in docs if kind == "extract" else []:
            prev = s.scalar(
                select(JobDocument.id)
                .join(Job, Job.id == JobDocument.job_id)
                .where(
                    JobDocument.document_id == d.id,
                    JobDocument.sha256 == d.sha256,
                    JobDocument.state.in_(("done", "reused")),
                    Job.profile_hash == row.profile_hash,
                    Job.pipeline_hash == ws.pipeline_hash,
                )
                .order_by(JobDocument.id.desc())
            )
            if prev is not None and d.sha256:
                reusable[d.id] = prev
        spec = pipeline_spec(services, ws) if kind == "extract" else SURVEY_PIPELINE
        to_process = [(d.id, d.uri, d.sha256, d.media_type) for d in docs]
        seconds = sum(
            _SECONDS.get(m, 2.0) + (d.size / 4000) * 0.2
            for (did, _u, _s, m), d in zip(to_process, docs, strict=True)
            if did not in reusable
        )
        estimate: dict[str, Any] = {
            "documents": len(to_process),
            "to_process": len(to_process) - len(reusable),
            "reused": len(reusable),
            "estimated_cpu_seconds": round(seconds + 15, 1),  # + model loading
            "llm": "low-confidence items only" if "adjudicator" in preset.stages else "none",
            "models": [m for st in preset.stages for m in _stage_models(st, preset.options)],
        }
        if kind == "survey":
            estimate = {
                "documents": len(to_process),
                "to_process": len(to_process),
                "reused": 0,
                "estimated_cpu_seconds": round(
                    sum(_SECONDS.get(m, 1.0) for _d, _u, _s, m in to_process) + 2, 1
                ),
                "llm": "none",
                "models": [],
                "kind": "survey",
            }
        return Plan(
            workspace_id=ws.id,
            profile_row_id=row.id,
            profile_hash=row.profile_hash,
            pipeline_hash=ws.pipeline_hash if kind == "extract" else "survey",
            preset=ws.preset,
            snapshot_hash=corpus.snapshot_hash,
            pipeline=spec,
            kind=kind,
            to_process=to_process,
            reusable=reusable,
            estimate=estimate,
        )


def pipeline_spec(services: Services, ws: Workspace) -> dict[str, Any]:
    """Stages, thresholds and options of the workspace's preset (jobs and previews)."""
    preset = get_preset(
        ws.preset, adjudicator_configured=bool(services.settings.adjudicator_provider)
    )
    from textloom.core.workspaces import pipeline_options

    thresholds = dict(preset.thresholds)
    thresholds.update(ws.overrides.get("ontology", {}).get("global_thresholds", {}))
    options = {**preset.options, **pipeline_options(ws.overrides)}
    return {"stages": preset.stages, "thresholds": thresholds, "options": options}


def _stage_models(stage: str, options: dict[str, Any] | None = None) -> list[str]:
    options = options or {}
    if stage == "linking" and not options.get("linking_embeddings"):
        return []
    if stage == "relations" and "relex" not in options.get("relation_extractors", ["relex"]):
        return []
    return {
        "linguistic": ["spacy-en-sm"],
        "mentions_gliner": ["gliner-multi"],
        "linking": ["minilm-multilingual"],
        "relations": ["gliner-relex-base"],
    }.get(stage, [])


def create_job(services: Services, plan: Plan, principal: str) -> str:
    with services.db.session() as s:
        job = Job(
            id=new_id("job"),
            workspace_id=plan.workspace_id,
            kind=plan.kind,
            profile_id=plan.profile_row_id,
            profile_hash=plan.profile_hash,
            pipeline_hash=plan.pipeline_hash,
            preset=plan.preset,
            snapshot_hash=plan.snapshot_hash,
            # W3C trace context: workers continue the caller's trace (NFR-OPS-01).
            options={"pipeline": plan.pipeline, "trace": tracing.carrier()},
            estimate=plan.estimate,
            principal=principal,
        )
        s.add(job)
        s.flush()
        for doc_id, uri, sha, media in plan.to_process:
            jd = JobDocument(
                job_id=job.id, document_id=doc_id, uri=uri, sha256=sha, media_type=media
            )
            s.add(jd)
            prev_id = plan.reusable.get(doc_id)
            if prev_id is not None:
                s.flush()
                _copy_facts(s, prev_id, jd, job)
        audit(
            s,
            principal,
            "start_extraction_job" if plan.kind == "extract" else "survey_languages",
            job.id,
            workspace=plan.workspace_id,
            documents=len(plan.to_process),
            reused=len(plan.reusable),
        )
        job_id = job.id
    finalize_if_done(services, job_id)
    return job_id


def _copy_facts(s: Session, prev_id: int, jd: JobDocument, job: Job) -> None:
    rows = list(s.scalars(select(FactRow).where(FactRow.job_document_id == prev_id)))
    for r in rows:
        s.add(
            FactRow(
                job_id=job.id,
                workspace_id=job.workspace_id,
                job_document_id=jd.id,
                fact_id=r.fact_id,
                document=r.document,
                kind=r.kind,
                subject=r.subject,
                predicate=r.predicate,
                object=r.object,
                status=r.status,
                confidence=r.confidence,
                violated_rule=r.violated_rule,
                payload=r.payload,
            )
        )
    for o in s.scalars(
        select(CandidateOccurrenceRow).where(CandidateOccurrenceRow.job_document_id == prev_id)
    ):
        s.add(
            CandidateOccurrenceRow(
                job_id=job.id,
                job_document_id=jd.id,
                document=o.document,
                key=o.key,
                kind=o.kind,
                payload=o.payload,
            )
        )
    prev = s.get(JobDocument, prev_id)
    jd.state, jd.facts = "reused", len(rows)
    jd.stats = dict(prev.stats) if prev else {}


# ------------------------------------------------------------------------- worker


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def claim(services: Services, owner: str) -> int | None:
    """Lease one pending (or expired) item. Returns its id or None."""
    now = utcnow()
    with services.db.session() as s:
        candidates = list(
            s.scalars(
                select(JobDocument.id)
                .join(Job, Job.id == JobDocument.job_id)
                .where(
                    Job.status.in_(ACTIVE),
                    or_(
                        JobDocument.state == "pending",
                        and_(JobDocument.state == "leased", JobDocument.lease_expires < now),
                    ),
                )
                .order_by(Job.created_at, JobDocument.id)
                .limit(5)
            )
        )
        for cid in candidates:
            res = s.execute(
                update(JobDocument)
                .where(
                    JobDocument.id == cid,
                    or_(
                        JobDocument.state == "pending",
                        and_(JobDocument.state == "leased", JobDocument.lease_expires < now),
                    ),
                )
                .values(
                    state="leased",
                    lease_owner=owner,
                    lease_expires=now + timedelta(seconds=LEASE_SECONDS),
                    attempts=JobDocument.attempts + 1,
                    updated_at=now,
                )
            )
            if getattr(res, "rowcount", 0) == 1:
                jd = s.get(JobDocument, cid)
                assert jd is not None
                job = s.get(Job, jd.job_id)
                if job is not None and job.status == "queued":
                    job.status, job.started_at = "running", now
                return cid
    return None


class PipelineCache:
    """One built pipeline per job configuration, reused across documents (warm models)."""

    def __init__(self, services: Services) -> None:
        from textloom.pipeline.runtime import ModelLoader

        cfg = services.settings
        self.loader = ModelLoader(
            cfg.file_config.licences,
            cfg.model_cache,
            offline=cfg.env == "production",
            device=cfg.device,
        )
        self._pipelines: dict[str, Any] = {}

    def get(self, key: str, spec: dict[str, Any]) -> Any:
        from textloom.pipeline.runtime import Pipeline

        if key not in self._pipelines:
            self._pipelines[key] = Pipeline.build(
                spec["stages"], spec["thresholds"], self.loader, spec.get("options", {})
            )
        return self._pipelines[key]


def process(services: Services, item_id: int, cache: PipelineCache) -> None:
    with services.db.session() as s:
        jd = s.get(JobDocument, item_id)
        assert jd is not None
        job = s.get(Job, jd.job_id)
        assert job is not None
        if job.status == "cancelled":
            jd.state = "cancelled"
            return
        prow = s.get(ProfileRow, job.profile_id)
        assert prow is not None
        profile = profile_from_row(prow)
        assert profile is not None
        shapes, uri, media, sha = prow.shapes_ttl, jd.uri, jd.media_type, jd.sha256
        spec, job_id, ws_id, doc_id = (
            job.options["pipeline"],
            job.id,
            job.workspace_id,
            jd.document_id,
        )
        attempts = jd.attempts
        cache_key = f"{job.profile_hash}:{job.pipeline_hash}"
        trace_ctx = cast(dict[str, str], job.options.get("trace") or {})
    from textloom.stages.parse import parse_bytes

    with (
        tracing.continued(trace_ctx),
        tracing.span(
            "job.document", job=job_id, document=doc_id, item=item_id, media_type=media
        ) as current,
    ):
        try:
            with tracing.span("document.parse", media_type=media) as parsed:
                data = services.storage.read_bytes(uri)
                doc = parse_bytes(
                    data,
                    uri=uri,
                    sha256=sha or "",
                    media_type=media,
                    parsing=services.settings.file_config.parsing,
                    limits=services.parse_limits,
                    licences=services.settings.file_config.licences,
                )
                tracing.set_attributes(
                    parsed, bytes=len(data), pages=doc.pages or 0, language=doc.language or ""
                )
            pipe = cache.get(cache_key, spec)
            ctx = pipe.run(doc, profile, entity_namespace(ws_id), shapes)
        except TextloomError as exc:
            tracing.set_attributes(current, outcome="failed", error_code=exc.code)
            _fail(services, item_id, doc_id, exc.code, exc.message, retry=False)
            return
        except Exception as exc:  # crash in a stage: retry once, then fail the document only
            tracing.set_attributes(current, outcome="crash", error_code=type(exc).__name__)
            msg = f"{type(exc).__name__}: {exc}"[:1000]
            traceback.print_exc()
            _fail(services, item_id, doc_id, "crash", msg, retry=attempts < MAX_ATTEMPTS)
            return
        statuses = Counter(f.status for f in ctx.facts)
        metrics.record_document(ctx)
        tracing.set_attributes(
            current,
            outcome="done",
            facts=len(ctx.facts),
            candidate_occurrences=len(ctx.candidates),
            language=doc.language or "",
        )
        with services.db.session() as s:
            jd = s.get(JobDocument, item_id)
            assert jd is not None
            s.execute(delete(FactRow).where(FactRow.job_document_id == item_id))
            s.execute(
                delete(CandidateOccurrenceRow).where(
                    CandidateOccurrenceRow.job_document_id == item_id
                )
            )
            for occ in ctx.candidates:
                s.add(
                    CandidateOccurrenceRow(
                        job_id=job_id,
                        job_document_id=item_id,
                        document=uri,
                        key=occ.key(),
                        kind=occ.kind,
                        payload=occ.model_dump(mode="json"),
                    )
                )
            for f in ctx.facts:
                s.add(
                    FactRow(
                        job_id=job_id,
                        workspace_id=ws_id,
                        job_document_id=item_id,
                        fact_id=f.id,
                        document=f.document,
                        kind=f.kind,
                        subject=f.subject,
                        predicate=f.predicate,
                        object=f.object,
                        status=f.status,
                        confidence=f.confidence,
                        violated_rule=f.violated_rule,
                        payload=f.model_dump(mode="json"),
                    )
                )
            jd.state, jd.facts, jd.error, jd.error_code = "done", len(ctx.facts), None, None
            jd.lease_owner, jd.lease_expires, jd.updated_at = None, None, utcnow()
            jd.stats = {
                "pages": doc.pages,
                "language": doc.language,
                "languages": dict(doc.languages),
                "fallback_languages": list(ctx.stats.get("fallback_languages", [])),
                "language_mode": ctx.stats.get("language_mode", "pack"),
                "mentions": len(ctx.mentions),
                "facts": dict(statuses),
                "timings": {k: round(v, 4) for k, v in ctx.timings.items()},
                "llm_tokens": ctx.llm_tokens,
                "classes": sorted({m.iri or m.entity_class or "" for m in ctx.mentions} - {""}),
                "cooccurrence": {
                    "sentences_with_concepts": int(ctx.stats.get("sentences_with_concepts", 0)),
                    "concept_sentences": dict(ctx.stats.get("concept_sentences", {})),
                },
                "candidate_occurrences": len(ctx.candidates),
                "instruction_like_sentences": int(ctx.stats.get("instruction_like_sentences", 0)),
            }
            d = s.get(Document, doc_id)
            if d is not None:
                d.state, d.language, d.pages, d.error = "parsed", doc.language, doc.pages, None
                d.languages = dict(doc.languages) or None
        finalize_if_done(services, job_id)


def _fail(
    services: Services, item_id: int, doc_id: int, code: str, message: str, retry: bool
) -> None:
    metrics.WORKER.inc("textloom_documents_total", outcome="retry" if retry else "failed")
    with services.db.session() as s:
        jd = s.get(JobDocument, item_id)
        assert jd is not None
        jd.state = "pending" if retry else "failed"
        jd.error, jd.error_code = message, code
        jd.lease_owner, jd.lease_expires, jd.updated_at = None, None, utcnow()
        d = s.get(Document, doc_id)
        if d is not None and not retry:
            d.state = "needs_ocr" if code == "needs_ocr" else "failed"
            d.error = message
        job_id = jd.job_id
    if not retry:
        finalize_if_done(services, job_id)


def run_worker(
    services: Services,
    *,
    max_items: int | None = None,
    owner: str | None = None,
    benchmarks: bool = True,
) -> int:
    """Process items until none is left (or ``max_items``), then queued benchmark runs.
    Returns the number of document items processed."""
    owner = owner or worker_id()
    cache = PipelineCache(services)
    done = 0
    from textloom.core.preview import run_next_preview

    while max_items is None or done < max_items:
        if run_next_preview(services, cache):
            continue  # previews are short and interactive: they go before job items
        item = claim(services, owner)
        if item is None:
            break
        process(services, item, cache)
        done += 1
    if benchmarks and (max_items is None or done < max_items):
        while run_next_benchmark(services):
            pass
    return done


def run_next_benchmark(services: Services) -> bool:
    """Run one queued benchmark run (FR-EVAL-01..03). Returns False when none is queued."""
    from textloom import __version__
    from textloom.evaluation.harness import report_markdown, run_benchmark
    from textloom.state.models import BenchmarkRun

    with services.db.session() as s:
        run = s.scalar(
            select(BenchmarkRun)
            .where(BenchmarkRun.status == "queued")
            .order_by(BenchmarkRun.created_at)
        )
        if run is None:
            return False
        res = s.execute(
            update(BenchmarkRun)
            .where(BenchmarkRun.id == run.id, BenchmarkRun.status == "queued")
            .values(status="running")
        )
        if getattr(res, "rowcount", 0) != 1:
            return True
        run_id, subset, system = run.id, run.subset, run.system
    root = services.settings.benchmark_data / "text2kgbench"
    try:
        commit_dir = sorted(p for p in root.iterdir() if p.is_dir())[-1]

        def provider(sys_name: str) -> Any:
            from textloom.llm import get_provider

            cfg = services.settings
            if sys_name == "llm-only":
                return get_provider(cfg.llm_provider)
            return get_provider(cfg.adjudicator_provider or cfg.llm_provider)

        result = run_benchmark(
            commit_dir,
            subset=subset,
            systems=[system],
            runs=1,
            model_cache=services.settings.model_cache,
            policy=services.settings.file_config.licences,
            provider_factory=provider,
        )
        metrics = result.table()[system]
        md = report_markdown(result, __version__, [])
        status = "succeeded"
    except (TextloomError, OSError, ValueError, IndexError) as exc:
        metrics, md, status = {"error": str(exc)[:500]}, None, "failed"
    with services.db.session() as s:
        row = s.get(BenchmarkRun, run_id)
        assert row is not None
        row.status, row.metrics, row.report_md = status, metrics, md
    return True


# ------------------------------------------------------------------------- finalise


def finalize_if_done(services: Services, job_id: str) -> None:
    with services.db.session() as s:
        job = s.get(Job, job_id)
        if job is None or job.status not in (*ACTIVE, "cancelled"):
            return
        items = list(s.scalars(select(JobDocument).where(JobDocument.job_id == job_id)))
        states = Counter(i.state for i in items)
        pending = states.get("pending", 0) or states.get("leased", 0)
        if pending and job.status != "cancelled":
            return
        facts = list(s.scalars(select(FactRow).where(FactRow.job_id == job_id)))
        candidates = aggregate_candidates(s, job, items)
        job.report = {
            **build_report(items, facts, job),
            "candidates_by_kind": dict(Counter(c.kind for c in candidates)),
        }
        job.counts = {"documents": dict(states), "facts": dict(Counter(f.status for f in facts))}
        if job.status != "cancelled":
            ok = states.get("done", 0) + states.get("reused", 0)
            failed = states.get("failed", 0)
            job.status = "succeeded" if failed == 0 else ("partial" if ok else "failed")
        job.finished_at = utcnow()


def aggregate_candidates(s: Session, job: Job, items: list[JobDocument]) -> list[Candidate]:
    """Aggregate the job's occurrences into candidates (FR-CAN-04)."""
    prow = s.get(ProfileRow, job.profile_id)
    profile = profile_from_row(prow) if prow is not None else None
    s.execute(delete(CandidateRow).where(CandidateRow.job_id == job.id))
    if profile is None:
        return []
    stats = CorpusStats()
    for i in items:
        stats.add(cast(dict[str, object], i.stats.get("cooccurrence") or {}))
    observations = [
        (o.document, Occurrence.model_validate(o.payload))
        for o in s.scalars(
            select(CandidateOccurrenceRow)
            .where(CandidateOccurrenceRow.job_id == job.id)
            .order_by(CandidateOccurrenceRow.id)
        )
    ]
    candidates = aggregate(observations, stats, profile)
    for c in candidates:
        s.add(
            CandidateRow(
                job_id=job.id,
                workspace_id=job.workspace_id,
                key=c.key,
                kind=c.kind,
                stage=c.stage,
                label=c.label,
                confidence=c.confidence,
                support_documents=c.support_documents,
                payload=c.model_dump(mode="json"),
            )
        )
    return candidates


def build_report(items: list[JobDocument], facts: list[FactRow], job: Job) -> dict[str, Any]:
    """FR-OUT-06: coverage, confidence bands, rejections by rule, cost and time."""
    bands = Counter(
        "high (>=0.9)"
        if f.confidence >= 0.9
        else "medium (0.7-0.9)"
        if f.confidence >= 0.7
        else "low (<0.7)"
        for f in facts
        if f.status != "rejected"
    )
    rejected = Counter(f.violated_rule or "unknown" for f in facts if f.status == "rejected")
    by_predicate = Counter(f.predicate for f in facts if f.kind != "class_assertion")
    rejected_by_predicate = Counter(f.predicate for f in facts if f.status == "rejected")
    class_facts: Counter[str] = Counter()
    for f in facts:
        if f.status == "rejected":
            continue
        if f.kind == "class_assertion":
            class_facts[f.object] += 1
        else:
            class_facts[f.subject] += 1
    docs_without = sorted(i.uri for i in items if i.state in ("done", "reused") and i.facts == 0)
    seconds = sum(sum(cast(dict[str, float], i.stats.get("timings") or {}).values()) for i in items)
    tokens = Counter[str]()
    for i in items:
        tokens.update(i.stats.get("llm_tokens") or {})
    return {
        "documents": len(items),
        "documents_without_facts": docs_without[:50],
        "documents_without_facts_count": len(docs_without),
        "failed": [
            {"uri": i.uri, "error": i.error_code, "message": (i.error or "")[:300]}
            for i in items
            if i.state == "failed"
        ][:50],
        "documents_in_language_fallback": sorted(
            i.uri for i in items if i.stats.get("language_mode") == "fallback"
        )[:50],
        "languages": language_summary(items),
        # Passages that read like instructions to an AI: kept as quoted data, no candidates
        # taken from them (ADR 0030).
        "instruction_like_passages": {
            i.uri: int(i.stats.get("instruction_like_sentences", 0))
            for i in items
            if i.stats.get("instruction_like_sentences")
        },
        "facts_by_status": dict(Counter(f.status for f in facts)),
        "facts_by_confidence": dict(bands),
        "rejected_by_rule": dict(rejected.most_common(20)),
        "facts_by_predicate": dict(by_predicate.most_common(50)),
        "rejected_by_predicate": dict(rejected_by_predicate.most_common(50)),
        "coverage_by_class": dict(class_facts.most_common(100)),
        "classes_seen": sorted({c for i in items for c in i.stats.get("classes", [])}),
        "cpu_seconds": round(seconds, 3),
        "llm_tokens": dict(tokens),
        "preset": job.preset,
    }


#: A document is "mixed" when its second language has at least this share of its letters.
MIXED_SHARE = 0.1


def language_summary(items: list[JobDocument]) -> dict[str, Any]:
    """Documents per main language, mixed-language documents and languages processed in
    fallback mode (no pack), from the per-document stats (FR-DOC-04, ADR 0028)."""
    main: Counter[str] = Counter()
    mixed: list[str] = []
    fallback: set[str] = set()
    for i in items:
        if i.state not in ("done", "reused"):
            continue
        main[str(i.stats.get("language") or "unknown")] += 1
        shares = cast(dict[str, float], i.stats.get("languages") or {})
        if len(shares) > 1 and sorted(shares.values(), reverse=True)[1] >= MIXED_SHARE:
            mixed.append(i.uri)
        fallback.update(cast(list[str], i.stats.get("fallback_languages") or []))
    return {
        "documents_by_language": dict(main.most_common()),
        "mixed_documents": sorted(mixed)[:50],
        "mixed_documents_count": len(mixed),
        "fallback_languages": sorted(fallback),
    }


def models_for_job(job: Job, services: Services) -> list[dict[str, Any]]:
    spec = job.options.get("pipeline", {})
    keys = {m for st in spec.get("stages", []) for m in _stage_models(st, spec.get("options"))}
    return [m for m in registry_report(services.settings.file_config.licences) if m["key"] in keys]


def cancel_job(services: Services, job_id: str, principal: str) -> str:
    with services.db.session() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise NotFoundError(f"no job {job_id!r}", hint="get_workspace lists recent jobs.")
        if job.status not in ACTIVE:
            raise ConflictError(
                f"the job is already {job.status}",
                hint="Only queued or running jobs can be cancelled.",
            )
        job.status = "cancelled"
        s.execute(
            update(JobDocument)
            .where(JobDocument.job_id == job_id, JobDocument.state == "pending")
            .values(state="cancelled")
        )
        audit(s, principal, "cancel_job", job_id)
    finalize_if_done(services, job_id)
    return "cancelled"


def job_facts(session: Session, job_id: str) -> list[Fact]:
    rows = session.scalars(select(FactRow).where(FactRow.job_id == job_id).order_by(FactRow.id))
    return [Fact.model_validate(r.payload) for r in rows]
