"""Fact assembly, ensemble scoring and validation (FR-EXT-07, FR-VAL-01..03).

1. **Assembly.** Entity mentions give class assertions; relation candidates give object and
   datatype property facts. The same statement from several extractors is one fact: its
   confidence is the noisy-or of their scores and its evidence the union of their spans.
2. **Review flags.** A fact rests on a mention with conflicting readings, or comes from a
   single extractor with a score below ``review_below`` (default 0.7): ``needs_review``.
3. **Validation.** Domain, range and datatype (with subclasses); maximum cardinality and
   functional properties (extra values beyond the limit, lowest confidence first, are
   rejected); disjoint classes; SHACL shapes through pySHACL (property-level results are
   mapped back to the facts that caused them). Rejected facts keep the rule they broke.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any, ClassVar

from textloom.pipeline.model import (
    Evidence,
    Fact,
    Mention,
    ValueMention,
    entity_iri,
    evidence_for,
    fact_id,
)
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate, domain_range_mode
from textloom.stages.linking import noisy_or

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
XSD = "http://www.w3.org/2001/XMLSchema#"


def _node(m: Mention, ns: str) -> tuple[str, str]:
    return (m.iri, m.text) if m.iri else (entity_iri(ns, m.text), m.text)


def _ev(ctx: Context, start: int, end: int, page: int | None) -> Evidence:
    return evidence_for(ctx.doc.text, ctx.doc.uri, ctx.doc.sha256, page, start, end)


def _year(value: Any) -> bool:
    if isinstance(value, str):
        return bool(re.fullmatch(r"[12]\d{3}", value.strip()))
    return _is_number(value) and float(value).is_integer() and 1000 <= float(value) <= 2999


def _literal_datatype(value: Any, declared: str | None) -> str:
    if declared and declared.endswith(("#date", "#dateTime")) and _year(value):
        return XSD + "gYear"  # "established in 2001": the date at year precision
    if declared:
        return declared
    if isinstance(value, float):
        return XSD + ("integer" if value.is_integer() else "decimal")
    return XSD + "string"


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_NUMERIC = ("integer", "int", "long", "nonNegativeInteger", "decimal", "double", "float")


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _numeric_text(value: Any) -> bool:
    try:
        float(str(value).replace(",", ""))
    except ValueError:
        return False
    return True


def _literal_ok(value: Any, datatype: str) -> bool:
    """Whether ``value`` can be written as ``datatype`` (FR-EXT-05): a bare day number is not
    a date, a fraction is not a year."""
    if datatype.endswith(("#date", "#dateTime")):
        return isinstance(value, date) or bool(_ISO_DATE.match(str(value)))
    if datatype.endswith("#gYear"):
        if isinstance(value, date) or _ISO_DATE.match(str(value)):
            return True
        if _is_number(value):
            return float(value).is_integer()
        return bool(re.fullmatch(r"-?\d{1,4}", str(value).strip()))
    if datatype.endswith(_NUMERIC):
        return _is_number(value) or _numeric_text(value)
    return True


def _literal_text(value: Any, datatype: str) -> str:
    """The lexical form of ``value`` for ``datatype``: ``1988``, not ``1988.0``, for a year."""
    if datatype.endswith("#gYear"):
        if isinstance(value, date):
            return str(value.year)
        if _ISO_DATE.match(str(value)):
            return str(value)[:4]
        if _is_number(value) and float(value).is_integer():
            return str(int(value))
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and datatype.endswith(
        ("integer", "int", "long", "nonNegativeInteger")
    ):
        return str(int(value))
    return str(value)


class _Draft:
    def __init__(self, **kw: Any) -> None:
        self.kw = kw
        self.scores: list[float] = []
        self.extractors: set[str] = set()
        self.evidence: dict[tuple[int, int], Evidence] = {}
        self.review = False
        self.ai = False

    def add(self, score: float, extractor: str, evidence: list[Evidence], review: bool) -> None:
        self.scores.append(score)
        self.extractors.add(extractor)
        for e in evidence:
            self.evidence[(e.start, e.end)] = e
        self.review = self.review or review


class ValidationStage:
    name: ClassVar[str] = "validation"
    models: ClassVar[tuple[str, ...]] = ()
    inputs: ClassVar[tuple[str, ...]] = ("linked_mentions", "relations", "profile", "shapes")
    outputs: ClassVar[tuple[str, ...]] = ("facts", "rejected")
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options
        self.soft = domain_range_mode(options) == "soft"

    # ---------------------------------------------------------------- assembly

    def run(self, ctx: Context) -> None:
        drafts: dict[tuple[str, str, str], _Draft] = {}
        ns = ctx.entity_namespace
        sent_page = {s.index: s.page for s in ctx.sentences}
        review_below = ctx.threshold("review_below", 0.7)

        for m in ctx.mentions:
            if not m.is_entity:
                continue
            assert m.entity_class is not None
            subj, label = _node(m, ns)
            key = (subj, RDF_TYPE, m.entity_class)
            d = drafts.setdefault(
                key,
                _Draft(
                    kind="class_assertion",
                    subject=subj,
                    subject_label=label,
                    predicate=RDF_TYPE,
                    object=m.entity_class,
                    object_label=m.entity_class.rsplit("/", 1)[-1],
                    sentence=m.sentence,
                ),
            )
            d.add(m.score, m.extractor, [_ev(ctx, m.start, m.end, m.page)], m.disagreement)

        for rc in ctx.relations:
            self._add_relation(ctx, drafts, rc, sent_page)

        facts: list[Fact] = []
        for (s, p, o), d in sorted(drafts.items()):
            confidence = noisy_or(*d.scores)
            single = len(d.extractors) == 1
            status = (
                "needs_review" if d.review or (single and confidence < review_below) else "valid"
            )
            facts.append(
                Fact(
                    id=fact_id(ctx.doc.sha256, s, p, o),
                    kind=d.kw["kind"],
                    subject=s,
                    subject_label=d.kw["subject_label"],
                    predicate=p,
                    object=d.kw["object"],
                    object_label=d.kw["object_label"],
                    object_is_literal=d.kw.get("object_is_literal", False),
                    datatype=d.kw.get("datatype"),
                    confidence=confidence,
                    status=status,
                    extractors=sorted(d.extractors),
                    ai_adjudicated=d.ai,
                    evidence=sorted(d.evidence.values(), key=lambda e: (e.start, e.end)),
                    document=ctx.doc.uri,
                    sentence=d.kw.get("sentence"),
                )
            )
        ctx.facts = facts
        bad = {k for k, d in drafts.items() if d.kw.get("bad_literal")}
        for f in ctx.facts:  # FR-EXT-05: the value cannot be written as the declared datatype
            if (
                f.kind == "datatype_property"
                and (f.subject, f.predicate, f"{f.object}^^{f.datatype}") in bad
            ):
                f.status, f.violated_rule = "rejected", f"datatype:{f.predicate}"
        self._validate(ctx)

    def _add_relation(
        self,
        ctx: Context,
        drafts: dict[tuple[str, str, str], _Draft],
        rc: RelationCandidate,
        sent_page: dict[int, int | None],
    ) -> None:
        ns = ctx.entity_namespace
        subj, slabel = _node(rc.subject, ns)
        page = sent_page.get(rc.sentence)
        lo = min(rc.subject.start, rc.object.start)
        hi = max(rc.subject.end, rc.object.end)
        evidence = [_ev(ctx, lo, hi, page)]
        review = rc.subject.disagreement or getattr(rc.object, "disagreement", False)
        if isinstance(rc.object, ValueMention):
            dt = _literal_datatype(rc.object.value, self._declared_datatype(ctx, rc.predicate))
            text = _literal_text(rc.object.value, dt)
            bad_literal = not _literal_ok(rc.object.value, dt)
            key = (subj, rc.predicate, f"{text}^^{dt}")
            d = drafts.setdefault(
                key,
                _Draft(
                    kind="datatype_property",
                    subject=subj,
                    subject_label=slabel,
                    predicate=rc.predicate,
                    object=text,
                    object_label=rc.object.text,
                    object_is_literal=True,
                    datatype=dt,
                    sentence=rc.sentence,
                    bad_literal=bad_literal,
                ),
            )
        else:
            obj, olabel = _node(rc.object, ns)
            rel = next((r for r in ctx.profile.body.relations if r.iri == rc.predicate), None)
            if rel is not None and rel.symmetric and obj < subj:
                subj, obj, slabel, olabel = obj, subj, olabel, slabel
            key = (subj, rc.predicate, obj)
            d = drafts.setdefault(
                key,
                _Draft(
                    kind="object_property",
                    subject=subj,
                    subject_label=slabel,
                    predicate=rc.predicate,
                    object=obj,
                    object_label=olabel,
                    sentence=rc.sentence,
                ),
            )
        d.add(rc.score, rc.extractor, evidence, review)
        d.ai = d.ai or rc.extractor == "llm"

    @staticmethod
    def _declared_datatype(ctx: Context, prop: str) -> str | None:
        v = next((v for v in ctx.profile.body.values if v.iri == prop), None)
        return v.datatype if v else None

    # ---------------------------------------------------------------- validation

    def _validate(self, ctx: Context) -> None:
        body = ctx.profile.body
        ancestors = {c.iri: set(c.ancestors) for c in body.concepts}
        types: dict[str, set[str]] = defaultdict(set)
        for f in ctx.facts:
            if f.kind == "class_assertion" and f.status != "rejected":
                types[f.subject] |= {f.object, *ancestors.get(f.object, set())}
        for c in body.concepts:  # concept subjects belong to themselves and their ancestors
            types[c.iri] |= {c.iri, *ancestors.get(c.iri, set())}
        rels = {r.iri: r for r in body.relations}
        vals = {v.iri: v for v in body.values}

        def reject(f: Fact, rule: str) -> None:
            f.status, f.violated_rule = "rejected", rule

        def out_of_bounds(f: Fact, rule: str) -> None:
            """FR-EXT-04: rejected; in soft mode (ADR 0022) kept for review, never valid."""
            if self.soft:
                f.status, f.violated_rule = "needs_review", rule
            else:
                reject(f, rule)

        for f in ctx.facts:
            if f.status == "rejected":  # already rejected with its own rule
                continue
            if f.kind == "object_property" and f.predicate in rels:
                r = rels[f.predicate]
                if r.domain and not types[f.subject] & set(r.domain_expanded):
                    out_of_bounds(f, f"domain:{r.iri}")
                elif r.range and not types[f.object] & set(r.range_expanded):
                    out_of_bounds(f, f"range:{r.iri}")
            elif f.kind == "datatype_property" and f.predicate in vals:
                v = vals[f.predicate]
                if v.domain and not types[f.subject] & set(v.domain_expanded):
                    out_of_bounds(f, f"domain:{v.iri}")
                elif (
                    v.datatype
                    and f.datatype
                    and v.datatype != f.datatype
                    and not (
                        v.datatype.endswith(("#date", "#dateTime")) and f.datatype == XSD + "gYear"
                    )
                ):
                    reject(f, f"datatype:{v.iri}")
        self._cardinality(ctx, types)
        self._disjoint(ctx)
        self._shacl(ctx, types)

    def _cardinality(self, ctx: Context, types: dict[str, set[str]]) -> None:
        limits: dict[tuple[str, str], int] = {}
        for p in ctx.profile.body.rules.functional_properties:
            limits[("*", p)] = 1
        for c in ctx.profile.body.rules.cardinality:
            if c.max is not None:
                limits[(c.cls, c.property)] = c.max
        groups: dict[tuple[str, str], list[Fact]] = defaultdict(list)
        for f in ctx.facts:
            if f.status != "rejected" and f.kind != "class_assertion":
                groups[(f.subject, f.predicate)].append(f)
        for (subj, pred), group in groups.items():
            limit = limits.get(("*", pred))
            for (cls, prop), n in limits.items():
                if prop == pred and cls != "*" and cls in types[subj]:
                    limit = n if limit is None else min(limit, n)
            if limit is None or len(group) <= limit:
                continue
            for f in sorted(group, key=lambda x: (-x.confidence, x.id))[limit:]:
                f.status, f.violated_rule = "rejected", f"max_cardinality:{pred}"

    def _disjoint(self, ctx: Context) -> None:
        pairs = {tuple(p) for p in ctx.profile.body.rules.disjoint}
        by_subject: dict[str, list[Fact]] = defaultdict(list)
        for f in ctx.facts:
            if f.kind == "class_assertion" and f.status != "rejected":
                by_subject[f.subject].append(f)
        for group in by_subject.values():
            ranked = sorted(group, key=lambda x: (-x.confidence, x.id))
            for i, keep in enumerate(ranked):
                if keep.status == "rejected":
                    continue
                for other in ranked[i + 1 :]:
                    if tuple(sorted((keep.object, other.object))) in pairs:
                        other.status, other.violated_rule = "rejected", "disjoint_classes"

    def _shacl(self, ctx: Context, types: dict[str, set[str]]) -> None:
        if not ctx.shapes_ttl or not any(s.properties for s in ctx.profile.body.rules.shapes):
            return
        live = [f for f in ctx.facts if f.status != "rejected"]
        if not live:
            return
        from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
        from rdflib import Graph, Literal, Namespace, URIRef

        sh = Namespace("http://www.w3.org/ns/shacl#")
        data = Graph()
        for f in live:
            obj = (
                Literal(f.object, datatype=URIRef(f.datatype) if f.datatype else None)
                if f.object_is_literal
                else URIRef(f.object)
            )
            data.add((URIRef(f.subject), URIRef(f.predicate), obj))
        rdf_type = URIRef(RDF_TYPE)
        for subject in {f.subject for f in live}:
            for cls in types.get(subject, set()):  # so sh:targetClass shapes apply
                data.add((URIRef(subject), rdf_type, URIRef(cls)))
        shapes = Graph().parse(data=ctx.shapes_ttl, format="turtle")
        result: Any = validate(  # pyright: ignore[reportUnknownVariableType]
            data, shacl_graph=shapes, inference="none", allow_warnings=True
        )
        report = result[1]
        assert isinstance(report, Graph)
        for result in report.subjects(sh.resultSeverity, None):
            focus = report.value(result, sh.focusNode)
            path = report.value(result, sh.resultPath)
            component = report.value(result, sh.sourceConstraintComponent)
            value = report.value(result, sh.value)
            rule = f"shacl:{str(component).rsplit('#', 1)[-1]}" if component else "shacl"
            for f in live:
                if URIRef(f.subject) != focus or (path is not None and URIRef(f.predicate) != path):
                    continue
                if value is not None and str(value) != f.object:
                    continue
                f.status, f.violated_rule = "rejected", rule
