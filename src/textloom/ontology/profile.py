"""Extraction profile models (FR-ONT-02, FR-ONT-03, FR-ONT-04, FR-ONT-05)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PatternKind = Literal["pref", "alt", "label", "local", "variant"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Pattern(_Frozen):
    """A lexical pattern compiled from a label. ``lower`` is the matching key; lemma
    matching is added by the spaCy matcher at M1 (attr=LEMMA)."""

    text: str
    lower: str
    lang: str | None
    kind: PatternKind
    # Short labels and acronyms ("CRV", "Toro") must match with their exact case.
    case_sensitive: bool = False


class ConceptEntry(_Frozen):
    iri: str
    pref_label: str | None
    # language ("" = none) -> labels
    labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    alt_labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    definition: str | None = None
    # OpenMetadata/Lakeloom fully qualified name, when the ontology carries one.
    fqn: str | None = None
    patterns: list[Pattern]
    # Labels too short to match on their own (e.g. "A"); reported by the quality report.
    unmatchable_labels: list[str] = Field(default_factory=list[str])
    parents: list[str] = Field(default_factory=list[str])
    ancestors: list[str] = Field(default_factory=list[str])
    threshold: float | None = None


class RelationEntry(_Frozen):
    iri: str
    label: str
    description: str | None
    # language ("" = none) -> labels / alternative labels (FR-ONT-06, ADR 0028)
    labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    alt_labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    domain: list[str]
    range: list[str]
    domain_expanded: list[str]
    range_expanded: list[str]
    symmetric: bool = False
    inverse: str | None = None


class ValueExtractor(_Frozen):
    iri: str
    label: str
    description: str | None
    labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    alt_labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    domain: list[str]
    domain_expanded: list[str]
    datatype: str | None
    unit: str | None
    functional: bool = False


class CardinalityRule(_Frozen):
    cls: str
    property: str
    min: int | None
    max: int | None


class ShapeProperty(_Frozen):
    path: str
    min_count: int | None = None
    max_count: int | None = None
    datatype: str | None = None
    cls: str | None = None
    pattern: str | None = None
    min_inclusive: float | None = None
    max_inclusive: float | None = None


class ShapeRule(_Frozen):
    shape: str
    target_classes: list[str]
    properties: list[ShapeProperty]


class ValidationRules(_Frozen):
    cardinality: list[CardinalityRule] = Field(default_factory=list[CardinalityRule])
    functional_properties: list[str] = Field(default_factory=list[str])
    disjoint: list[tuple[str, str]] = Field(default_factory=list[tuple[str, str]])
    shapes: list[ShapeRule] = Field(default_factory=list[ShapeRule])


class Overrides(_Frozen):
    """Workspace-level overrides (FR-ONT-05). Part of the profile hash."""

    thresholds: dict[str, float] = Field(default_factory=dict[str, float])
    excluded_classes: list[str] = Field(default_factory=list[str])
    local_synonyms: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    stop_terms: list[str] = Field(default_factory=list[str])


class QualityIssueList(_Frozen):
    count: int
    items: list[str]


class QualityReport(_Frozen):
    """Guidance quality (FR-ONT-04); used by guide signal G11."""

    concepts: int
    relations: int
    values: int
    classes_without_label: QualityIssueList
    classes_without_definition: QualityIssueList
    concepts_without_synonyms: QualityIssueList
    object_properties_without_domain_range: QualityIssueList
    datatype_properties_without_domain: QualityIssueList
    ambiguous_labels: dict[str, list[str]]
    unmatchable_labels: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    level: Literal["good", "fair", "weak"]

    def summary(self, sample: int = 5) -> dict[str, object]:
        def short(issue: QualityIssueList) -> dict[str, object]:
            return {"count": issue.count, "sample": issue.items[:sample]}

        return {
            "level": self.level,
            "concepts": self.concepts,
            "relations": self.relations,
            "values": self.values,
            "classes_without_label": short(self.classes_without_label),
            "classes_without_definition": short(self.classes_without_definition),
            "concepts_without_synonyms": short(self.concepts_without_synonyms),
            "object_properties_without_domain_range": short(
                self.object_properties_without_domain_range
            ),
            "datatype_properties_without_domain": short(self.datatype_properties_without_domain),
            "unmatchable_labels": {
                "count": len(self.unmatchable_labels),
                "sample": dict(list(self.unmatchable_labels.items())[:sample]),
            },
            "ambiguous_labels": {
                "count": len(self.ambiguous_labels),
                "sample": dict(list(self.ambiguous_labels.items())[:sample]),
            },
        }


class SourceInfo(_Frozen):
    """Where the ontology came from. Recorded with the profile but not hashed, so the same
    bytes from two sources give the same profile hash (FR-ONT-03)."""

    name: str
    kind: str
    release: str | None
    locator: str
    ontology_sha256: str
    shapes_sha256: str | None


class ProfileBody(_Frozen):
    """Everything that is hashed."""

    compiler_version: str
    ontology_sha256: str
    shapes_sha256: str | None
    overrides: Overrides
    concepts: list[ConceptEntry]
    relations: list[RelationEntry]
    values: list[ValueExtractor]
    rules: ValidationRules


class Profile(_Frozen):
    profile_hash: str
    source: SourceInfo
    body: ProfileBody
    quality: QualityReport
