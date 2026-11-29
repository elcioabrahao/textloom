"""Preview extraction (M0 scope, ADR 0007).

M0 has no NLP stages yet, so the preview parses up to N documents (or a passage) and finds the
profile's lexical patterns in the text. Results are returned, not persisted; only a preview
record is stored so the guide knows calibration happened (signal G10). M1 replaces the matcher
with the configured pipeline.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from textloom.core.profiles import profile_from_row
from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row
from textloom.documents import ParsedDocument
from textloom.errors import NotFoundError, TextloomError, ValidationError
from textloom.ontology.profile import Profile
from textloom.stages.parse import parse_bytes
from textloom.stages.parse_text import parse_text
from textloom.state.db import audit
from textloom.state.models import Document, Preview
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
