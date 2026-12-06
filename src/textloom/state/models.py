"""SQLAlchemy models of the state store (TC-10).

Facts, candidates and jobs arrive in M1/M2. M0 holds corpora, documents, ontology profiles,
workspaces, previews and the audit log.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JSON, list[Any]: JSON}


class Corpus(Base):
    """FR-DOC-07: a named set of URIs and prefixes inside the allowed buckets."""

    __tablename__ = "corpora"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    uris: Mapped[list[Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Errors found while listing (forbidden URIs, credentials failing) -> guide signal G2.
    access_errors: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Document(Base):
    """FR-DOC-04: one registered document."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("corpus_id", "uri"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    corpus_id: Mapped[str] = mapped_column(ForeignKey("corpora.id", ondelete="CASCADE"))
    uri: Mapped[str] = mapped_column(String(2000))
    etag: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    media_type: Mapped[str] = mapped_column(String(100))
    language: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Share of letters per language when a document mixes languages (ADR 0028).
    languages: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # registered | parsed | failed | unsupported | needs_ocr | too_large | removed
    state: Mapped[str] = mapped_column(String(20), default="registered")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    change: Mapped[str] = mapped_column(String(10), default="added")  # added|changed|same|removed
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Profile(Base):
    """FR-ONT-02/03: a compiled extraction profile, keyed by its content hash."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(200), index=True)
    profile_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ontology_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    release: Mapped[str | None] = mapped_column(String(200), nullable=True)
    compiler_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # ok | failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    profile_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    shapes_ttl: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Newest release seen at the source when this profile was loaded (guide signal G8).
    latest_release: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Workspace(Base):
    """FR-WS-01: corpus + ontology source + pipeline configuration."""

    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    corpus_id: Mapped[str] = mapped_column(ForeignKey("corpora.id"))
    ontology_source: Mapped[str] = mapped_column(String(2000))
    preset: Mapped[str] = mapped_column(String(50))
    overrides: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    active_profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    pipeline_hash: Mapped[str] = mapped_column(String(64))
    profile_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pipeline_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Preview(Base):
    """A preview run (G10, ADR 0007, ADR 0018).

    ``lexical`` previews run in the server and store only the summary. ``pipeline`` previews
    are queued for a worker, which runs the workspace's preset on a few documents and keeps
    the bounded result here; no facts or candidates are created.
    """

    __tablename__ = "previews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    profile_hash: Mapped[str] = mapped_column(String(64))
    pipeline_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    mode: Mapped[str] = mapped_column(String(20), default="lexical", server_default="lexical")
    # queued -> running -> done | failed (lexical previews are created "done")
    status: Mapped[str] = mapped_column(
        String(20), default="done", server_default="done", index=True
    )
    request: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEntry(Base):
    """NFR-SEC-08: every write, job, submission and export."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    principal: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(2000))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Job(Base):
    """An asynchronous run of the pipeline over a corpus snapshot (FR-EXT-10, NFR-DEP-04)."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20), default="extract")
    # queued | running | succeeded | partial | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id"))
    profile_hash: Mapped[str] = mapped_column(String(64))
    pipeline_hash: Mapped[str] = mapped_column(String(64))
    preset: Mapped[str] = mapped_column(String(50))
    snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    estimate: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    counts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    principal: Mapped[str] = mapped_column(String(200), default="local")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobDocument(Base):
    """Per-document work item, leased by workers; the unit of resumability."""

    __tablename__ = "job_documents"
    __table_args__ = (UniqueConstraint("job_id", "document_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    uri: Mapped[str] = mapped_column(String(2000))
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    media_type: Mapped[str] = mapped_column(String(100))
    # pending | leased | done | reused | failed | cancelled
    state: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    lease_owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    facts: Mapped[int] = mapped_column(Integer, default=0)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FactRow(Base):
    """A fact produced by a job, with its evidence (FR-VAL-02, FR-VAL-03)."""

    __tablename__ = "facts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    job_document_id: Mapped[int] = mapped_column(ForeignKey("job_documents.id", ondelete="CASCADE"))
    fact_id: Mapped[str] = mapped_column(String(40), index=True)
    document: Mapped[str] = mapped_column(String(2000))
    kind: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(2000))
    predicate: Mapped[str] = mapped_column(String(2000), index=True)
    object: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    violated_rule: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class BenchmarkRun(Base):
    """One benchmark run of one system (FR-EVAL-01..03)."""

    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    benchmark: Mapped[str] = mapped_column(String(100))
    subset: Mapped[str] = mapped_column(String(50))
    system: Mapped[str] = mapped_column(String(50))
    config_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CandidateOccurrenceRow(Base):
    """One candidate observation in one document of a job (input to the aggregation)."""

    __tablename__ = "candidate_occurrences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    job_document_id: Mapped[int] = mapped_column(
        ForeignKey("job_documents.id", ondelete="CASCADE"), index=True
    )
    document: Mapped[str] = mapped_column(String(2000))
    key: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class CandidateRow(Base):
    """A candidate aggregated over a job's documents (FR-CAN-04)."""

    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("job_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    key: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    stage: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(2000))
    confidence: Mapped[float] = mapped_column(Float)
    support_documents: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class CandidateMark(Base):
    """A review decision on a candidate, by a human (FR-CAN-06). Kept across jobs by key;
    the latest row per (workspace, key) is the current mark."""

    __tablename__ = "candidate_marks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    key: Mapped[str] = mapped_column(String(40), index=True)
    mark: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    principal: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FactMark(Base):
    """A human decision on a fact (FR-VAL-04, ADR 0029): ``accepted`` makes a fact valid,
    ``rejected`` removes it from exports. Kept across jobs by the stable fact id; the latest
    row per (workspace, fact) is the current decision."""

    __tablename__ = "fact_marks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    fact_id: Mapped[str] = mapped_column(String(40), index=True)
    mark: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    principal: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Submission(Base):
    """Where accepted candidates went: a Lakeloom draft proposal (FR-OUT-03, FR-OUT-05), or,
    with ``model == "local"``, a local delivery (ontology patch written, synonyms applied to
    the workspace; ADR 0029), recorded as ``applied``."""

    __tablename__ = "submissions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str] = mapped_column(String(100))
    proposal_id: Mapped[str] = mapped_column(String(200), index=True)
    # draft | submitted | changes_requested | applied | apply_failed | rejected | discarded
    status: Mapped[str] = mapped_column(String(30), default="draft")
    keys: Mapped[list[Any]] = mapped_column(JSON, default=list)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
