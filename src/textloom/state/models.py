"""SQLAlchemy models of the state store (TC-10).

Facts, candidates and jobs arrive in M1/M2. M0 holds corpora, documents, ontology profiles,
workspaces, previews and the audit log.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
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
    """A preview run (results not persisted; only the record, so the guide sees it, G10)."""

    __tablename__ = "previews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    profile_hash: Mapped[str] = mapped_column(String(64))
    pipeline_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEntry(Base):
    """NFR-SEC-08: every write, job, submission and export."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    principal: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(2000))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
