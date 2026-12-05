"""Data that flows through the pipeline (FR-EXT-01..09, FR-VAL-03).

Offsets are character offsets into ``ParsedDocument.text``. Every fact carries at least one
located :class:`Evidence` (FR-VAL-03); ``Fact.validate_evidence`` enforces it.

A mention is either

- a **concept mention**: the text names an ontology concept ("Robusto" for ``cigars:Robusto``);
  the concept IRI itself is the subject or object of facts; or
- an **entity mention**: a named thing typed by a class ("AWH Engineering College" typed
  ``University``); facts use a minted individual IRI and a class-assertion fact types it.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from textloom.languages import articles_pattern

Extractor = Literal[
    "lexical", "lexical_lemma", "gliner", "relex", "rules", "values", "llm", "proper_name"
]
LinkMethod = Literal["exact", "lemma", "fuzzy", "embedding", "type"]
FactKind = Literal["class_assertion", "object_property", "datatype_property"]
FactStatus = Literal["valid", "needs_review", "rejected"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sentence(_M):
    index: int
    unit: int
    start: int
    end: int
    page: int | None
    #: Language of the sentence's text unit (FR-EXT-11, ADR 0028).
    language: str = "en"


class Mention(_M):
    """A span recognised as referring to a concept or an entity of a class (FR-EXT-02)."""

    id: str
    start: int
    end: int
    text: str
    sentence: int
    page: int | None
    extractor: Extractor
    score: float
    # Concept IRIs the span names (concept mention) ...
    concepts: list[str] = Field(default_factory=list[str])
    # ... or the class an entity mention was typed with (GLiNER label).
    entity_class: str | None = None
    # Filled by linking (FR-EXT-03).
    iri: str | None = None
    link_method: LinkMethod | None = None
    link_score: float | None = None
    agreeing: list[str] = Field(default_factory=list[str])
    # Other readings of the same span (e.g. "gliner:<class IRI>" that does not fit the concept).
    alternatives: list[str] = Field(default_factory=list[str])
    disagreement: bool = False

    @property
    def is_entity(self) -> bool:
        return self.iri is None and self.entity_class is not None

    def types(self, ancestors: dict[str, list[str]]) -> set[str]:
        """Classes this mention belongs to, with their ancestors (for domain/range checks)."""
        base = [self.iri] if self.iri else ([self.entity_class] if self.entity_class else [])
        out: set[str] = set()
        for c in base:
            out.add(c)
            out.update(ancestors.get(c, []))
        return out


class ValueMention(_M):
    """A literal found in text, normalised (FR-EXT-05)."""

    start: int
    end: int
    text: str
    sentence: int
    value: Any
    datatype: str | None
    unit: str | None
    kind: Literal["number", "date", "string"]


class Evidence(_M):
    """Located source of a fact or candidate (FR-VAL-03): document, hash, page, offsets."""

    document: str
    sha256: str
    page: int | None
    start: int
    end: int
    exact: str
    prefix: str = ""
    suffix: str = ""


class Fact(_M):
    id: str
    kind: FactKind
    subject: str
    subject_label: str
    predicate: str
    object: str
    object_label: str
    object_is_literal: bool = False
    datatype: str | None = None
    confidence: float
    status: FactStatus = "valid"
    violated_rule: str | None = None
    extractors: list[str]
    ai_adjudicated: bool = False
    evidence: list[Evidence]
    document: str
    sentence: int | None = None

    @model_validator(mode="after")
    def validate_evidence(self) -> Fact:
        if not self.evidence:
            raise ValueError("a fact needs at least one located piece of evidence (FR-VAL-03)")
        return self


def fact_id(*parts: str) -> str:
    return "f_" + hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:20]


def mention_id(doc_sha: str, start: int, end: int, extractor: str) -> str:
    return "m_" + hashlib.sha256(f"{doc_sha}:{start}:{end}:{extractor}".encode()).hexdigest()[:16]


_SLUG = re.compile(r"[^A-Za-z0-9]+")


def entity_iri(namespace: str, text: str) -> str:
    """Deterministic IRI for an individual named in text (FR-EXT-09)."""
    slug = _SLUG.sub("_", text.strip()).strip("_") or "entity"
    return f"{namespace.rstrip('/')}/{slug}"


def trim_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Drop a leading article and surrounding whitespace/punctuation from an entity span."""
    segment = text[start:end]
    m = articles_pattern().match(segment)
    before = text[:start].rstrip()
    # A capitalised article inside a sentence belongs to a title ("... The Flame of Love").
    in_title = segment[:1].isupper() and bool(before) and before[-1] not in ".!?:;\n"
    if m and len(segment) > m.end() and not in_title:
        start += m.end()
    while start < end and text[start] in " \t\n\"'(":
        start += 1
    while end > start and text[end - 1] in " \t\n\"'),.;:":
        end -= 1
    return start, end


def evidence_for(
    doc_text: str, uri: str, sha: str, page: int | None, start: int, end: int
) -> Evidence:
    return Evidence(
        document=uri,
        sha256=sha,
        page=page,
        start=start,
        end=end,
        exact=doc_text[start:end],
        prefix=doc_text[max(0, start - 32) : start],
        suffix=doc_text[end : end + 32],
    )
