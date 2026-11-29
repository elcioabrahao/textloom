"""Corpora and document inventory (FR-DOC-01, -02, -03, -04, -07, -08)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from textloom.core.services import Services, new_id
from textloom.documents import is_supported, media_type_for
from textloom.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TextloomError,
    ValidationError,
)
from textloom.state.db import audit
from textloom.state.models import Corpus, Document, utcnow


def get_corpus(session: Session, ref: str) -> Corpus:
    corpus = session.get(Corpus, ref) or session.scalar(select(Corpus).where(Corpus.name == ref))
    if corpus is None:
        raise NotFoundError(
            f"no corpus {ref!r}",
            hint="Register it first with register_corpus, or check the name with get_next_steps.",
        )
    return corpus


def register_corpus(
    services: Services, name: str, uris: list[str], principal: str
) -> RefreshResult:
    """Create a corpus and take its first inventory snapshot."""
    if not name.strip():
        raise ValidationError("the corpus needs a name", hint="Give the corpus a short name.")
    if not uris:
        raise ValidationError(
            "a corpus needs at least one URI or prefix",
            hint="Pass URIs inside the allowed buckets listed by get_server_info.",
        )
    normalised = sorted({str(services.storage.allowlist.check(u)) for u in uris})
    with services.db.session() as s:
        if s.scalar(select(Corpus).where(Corpus.name == name)) is not None:
            raise ConflictError(
                f"a corpus named {name!r} already exists",
                hint="Use refresh_corpus to update it, or choose another name.",
            )
        corpus = Corpus(id=new_id("corp"), name=name, uris=normalised, access_errors=[])
        s.add(corpus)
        audit(s, principal, "register_corpus", corpus.id, name=name, uris=normalised)
        corpus_id = corpus.id
    return refresh_corpus(services, corpus_id, principal)


@dataclass
class RefreshResult:
    corpus_id: str
    added: int
    changed: int
    removed: int
    unchanged: int
    by_state: dict[str, int]
    access_errors: list[dict[str, Any]]
    snapshot_hash: str


def refresh_corpus(services: Services, ref: str, principal: str) -> RefreshResult:
    """Re-list the corpus: detect added, changed and removed documents (FR-DOC-07).

    Errors on one URI (forbidden after a configuration change, failing credentials) are
    recorded on the corpus for guide signal G2; they do not stop the other URIs.
    """
    limit_bytes = services.parse_limits.max_bytes
    with services.db.session() as s:
        corpus = get_corpus(s, ref)
        existing = {
            d.uri: d for d in s.scalars(select(Document).where(Document.corpus_id == corpus.id))
        }
        seen: set[str] = set()
        errors: list[dict[str, Any]] = []
        counts = {"added": 0, "changed": 0, "unchanged": 0, "removed": 0}
        for uri in corpus.uris:
            try:
                objects = list(services.storage.list(uri))
            except ForbiddenError as exc:
                errors.append({"uri": uri, "error": exc.code, "message": exc.message})
                continue
            except TextloomError as exc:
                errors.append({"uri": uri, "error": exc.code, "message": exc.message})
                continue
            for obj in objects:
                if obj.uri in seen:
                    continue
                seen.add(obj.uri)
                doc = existing.get(obj.uri)
                if (
                    doc is not None
                    and doc.state != "removed"
                    and doc.etag == obj.etag
                    and obj.etag is not None
                ):
                    doc.change = "same"
                    counts["unchanged"] += 1
                    continue
                state, error, media_type, digest = _inspect(
                    services, obj.uri, obj.size, limit_bytes
                )
                if doc is None:
                    doc = Document(corpus_id=corpus.id, uri=obj.uri, media_type=media_type)
                    s.add(doc)
                    doc.change = "added"
                    counts["added"] += 1
                elif doc.sha256 == digest and doc.state != "removed":
                    doc.change = "same"
                    counts["unchanged"] += 1
                else:
                    doc.change = "changed"
                    counts["changed"] += 1
                    doc.language = None
                    doc.pages = None
                doc.etag, doc.size, doc.media_type = obj.etag, obj.size, media_type
                doc.sha256 = digest
                if doc.change != "same" or doc.state in ("removed", "failed"):
                    doc.state, doc.error = state, error
                doc.updated_at = utcnow()
        for uri, doc in existing.items():
            if uri not in seen and doc.state != "removed":
                doc.state, doc.change = "removed", "removed"
                doc.updated_at = utcnow()
                counts["removed"] += 1
        s.flush()
        rows = s.execute(
            select(Document.uri, Document.sha256)
            .where(Document.corpus_id == corpus.id, Document.state != "removed")
            .order_by(Document.uri)
        ).all()
        snapshot = hashlib.sha256(
            "\n".join(f"{u}\t{h}" for u, h in rows).encode("utf-8")
        ).hexdigest()
        corpus.snapshot_hash = snapshot
        corpus.refreshed_at = utcnow()
        corpus.access_errors = errors
        by_state = document_counts(s, corpus.id)
        audit(s, principal, "refresh_corpus", corpus.id, **counts, errors=len(errors))
        return RefreshResult(
            corpus_id=corpus.id,
            added=counts["added"],
            changed=counts["changed"],
            removed=counts["removed"],
            unchanged=counts["unchanged"],
            by_state=by_state,
            access_errors=errors,
            snapshot_hash=snapshot,
        )


def _inspect(
    services: Services, uri: str, size: int, limit_bytes: int
) -> tuple[str, str | None, str, str | None]:
    """(state, error, media_type, sha256) for one object, without parsing it."""
    if not is_supported(uri):
        return "unsupported", "format not supported in v1", "application/octet-stream", None
    media_type = media_type_for(uri)
    if size > limit_bytes:
        return "too_large", f"{size} bytes is above the limit of {limit_bytes}", media_type, None
    try:
        data = services.storage.read_bytes(uri)
    except TextloomError as exc:
        return "failed", exc.message, media_type, None
    return "registered", None, media_type, hashlib.sha256(data).hexdigest()


def document_counts(session: Session, corpus_id: str) -> dict[str, int]:
    rows = session.execute(
        select(Document.state, func.count())
        .where(Document.corpus_id == corpus_id)
        .group_by(Document.state)
        .order_by(Document.state)
    ).all()
    return {state: int(n) for state, n in rows}


def list_documents(
    services: Services, ref: str, state: str | None, cursor: int, limit: int
) -> tuple[list[dict[str, Any]], int | None]:
    limit = max(1, min(limit, 200))
    with services.db.session() as s:
        corpus = get_corpus(s, ref)
        q = select(Document).where(Document.corpus_id == corpus.id, Document.id > cursor)
        if state:
            q = q.where(Document.state == state)
        docs = list(s.scalars(q.order_by(Document.id).limit(limit + 1)))
        more = len(docs) > limit
        docs = docs[:limit]
        items = [
            {
                "uri": d.uri,
                "state": d.state,
                "media_type": d.media_type,
                "size": d.size,
                "sha256": d.sha256,
                "etag": d.etag,
                "language": d.language,
                "pages": d.pages,
                "change": d.change,
                "error": d.error,
            }
            for d in docs
        ]
        return items, (docs[-1].id if more and docs else None)
