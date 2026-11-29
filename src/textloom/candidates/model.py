"""Vocabulary candidates (FR-CAN-01..06, FR-VAL-03).

A candidate is a proposed change to the model, never a fact about the world:

- ``term``: a new concept (optionally under a ``parent``), stage *vocabulary*;
- ``synonym``: a new label for an existing ``concept``, stage *thesaurus*;
- ``broader``: ``child`` sits under ``parent`` (either may be new), stage *taxonomy*;
- ``related``: an associative link between two existing concepts, stage *thesaurus*.

Definitions are never generated: a candidate carries the definitional passages found in the
text ("X is a ...") for the specialist to write the definition (FR-CAN-05).
"""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from textloom.pipeline.model import Evidence

CandidateKind = Literal["term", "synonym", "broader", "related"]
Stage = Literal["vocabulary", "taxonomy", "thesaurus", "ontology"]
Method = Literal["nlp_noun_phrase", "nlp_named_entity", "nlp_pattern", "nlp_relation"]
Mark = Literal["accepted", "rejected", "deferred"]
STAGE_OF: dict[str, Stage] = {
    "term": "vocabulary",
    "synonym": "thesaurus",
    "broader": "taxonomy",
    "related": "thesaurus",
}
_WS = re.compile(r"\s+")


def norm_label(text: str) -> str:
    return _WS.sub(" ", text.strip().strip("\"'\u201c\u201d\u2018\u2019")).lower()


class Occurrence(BaseModel):
    """One observation in one document (produced by the ``candidates`` stage)."""

    model_config = ConfigDict(extra="forbid")

    kind: CandidateKind
    label: str  # the surface text proposed (term, synonym, child)
    lemma: str | None = None  # base form used to group terms ("cigars" -> "cigar")
    concept: str | None = None  # existing concept IRI (synonym target, related A)
    parent: str | None = None  # parent: concept IRI, or a label when the parent is new
    other: str | None = None  # related B (concept IRI)
    method: Method
    score: float
    evidence: Evidence
    definitional: bool = False  # the passage defines the label ("X is a ...")

    def key(self) -> str:
        parts = [
            self.kind,
            norm_label(self.label),
            self.concept or "",
            (self.parent or "").lower(),
            self.other or "",
        ]
        if self.kind == "term":  # one term per base form; the parent is an attribute
            parts = [self.kind, norm_label(self.lemma or self.label)]
        if self.kind == "related":  # symmetric
            a, b = sorted([self.concept or "", self.other or ""])
            parts = [self.kind, a, b]
        return "c_" + hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:20]


class Candidate(BaseModel):
    """Aggregated over a job's documents (FR-CAN-04)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    kind: CandidateKind
    stage: Stage
    label: str
    concept: str | None = None
    parent: str | None = None
    other: str | None = None
    methods: list[Method]
    support_documents: int
    occurrences: int
    confidence: float
    score: float = 0.0  # C-value (terms) or PMI (related)
    evidence: list[Evidence] = Field(default_factory=list[Evidence])
    definitional_passages: list[Evidence] = Field(default_factory=list[Evidence])
