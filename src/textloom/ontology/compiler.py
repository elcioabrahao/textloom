"""Profile compiler and guidance-quality report (FR-ONT-02, FR-ONT-03, FR-ONT-04, FR-ONT-05).

Compilation is deterministic: every list is sorted, the hashed body is serialised as canonical
JSON, and nothing depends on triple order, time or environment. The same ontology bytes,
shapes bytes, overrides and compiler version give the same ``profile_hash``.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, PROV, RDF, RDFS, SH, SKOS, XSD
from rdflib.term import Node

from textloom.errors import ValidationError
from textloom.ontology.loaders import OntologyBundle
from textloom.ontology.profile import (
    CardinalityRule,
    ConceptEntry,
    Overrides,
    Pattern,
    PatternKind,
    Profile,
    ProfileBody,
    QualityIssueList,
    QualityReport,
    RelationEntry,
    ShapeProperty,
    ShapeRule,
    SourceInfo,
    ValidationRules,
    ValueExtractor,
)

COMPILER_VERSION = "0.1.0"
MIN_LABEL_LENGTH = 2  # shorter labels ("A") cannot be matched on their own
SHORT_LABEL_LENGTH = 4  # labels up to this length, and acronyms, match with exact case
QUDT = Namespace("http://qudt.org/schema/qudt/")
OM_FQN = URIRef("https://open-metadata.org/ontology/fullyQualifiedName")
IGNORED_NAMESPACES: tuple[str, ...] = tuple(
    str(ns) for ns in (RDF, RDFS, OWL, SKOS, XSD, SH, DCTERMS, PROV)
)


def _ignored(iri: str) -> bool:
    return iri.startswith(IGNORED_NAMESPACES)


def _local_name(iri: str) -> str:
    for sep in ("#", "/"):
        if sep in iri:
            iri = iri.rsplit(sep, 1)[-1] or iri
    return iri.replace("%20", " ")


def _literals(g: Graph, s: Node, p: URIRef) -> list[Literal]:
    return sorted(
        (o for o in g.objects(s, p) if isinstance(o, Literal)),
        key=lambda x: (x.language or "", str(x)),
    )


def _first_text(g: Graph, s: Node, *preds: URIRef) -> str | None:
    for p in preds:
        lits = _literals(g, s, p)
        if lits:
            en = [lit for lit in lits if lit.language in (None, "en")]
            return str((en or lits)[0])
    return None


def _named(g: Graph, s: Node, p: URIRef) -> list[str]:
    return sorted({str(o) for o in g.objects(s, p) if isinstance(o, URIRef)})


def _by_lang(lits: Iterable[Literal]) -> dict[str, list[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for lit in lits:
        out[lit.language or ""].add(str(lit))
    return {k: sorted(v) for k, v in sorted(out.items())}


def _variants(text: str, lang: str | None) -> list[str]:
    """Case and simple plural variants. Lemmas are handled by the M1 spaCy matcher."""
    out = {text.lower()}
    if lang in (None, "", "en") and text and text[-1].isalpha():
        words = text.lower().split()
        last = words[-1]
        if last.endswith("s"):
            return sorted(out)  # already plural or a mass noun: no guess
        if last.endswith("y") and len(last) > 2 and last[-2] not in "aeiou":
            plural = last[:-1] + "ies"
        elif last.endswith(("x", "z", "ch", "sh")):
            plural = last + "es"
        else:
            plural = last + "s"
        out.add(" ".join([*words[:-1], plural]))
    return sorted(out)


def _closure(start: Iterable[str], edges: dict[str, list[str]]) -> list[str]:
    seen: set[str] = set()
    stack = list(start)
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(edges.get(node, []))
    return sorted(seen)


def parse_graph(data: bytes, fmt: str, what: str) -> Graph:
    g = Graph()
    try:
        g.parse(data=data, format=fmt)
    except Exception as exc:
        raise ValidationError(
            f"the {what} could not be parsed as {fmt}: {type(exc).__name__}: {exc}"[:500],
            hint="Check that the file is valid RDF (Turtle, RDF/XML or JSON-LD).",
        ) from exc
    return g


def _resolve_iri(ref: str, by_iri: set[str], by_label: dict[str, list[str]]) -> str | None:
    if ref in by_iri:
        return ref
    matches = by_label.get(ref.lower(), [])
    return matches[0] if len(matches) == 1 else None


def compile_profile(bundle: OntologyBundle, overrides: Overrides | None = None) -> Profile:
    overrides = overrides or Overrides()
    g = parse_graph(bundle.ontology_bytes, bundle.ontology_format, "ontology")
    shapes = (
        parse_graph(bundle.shapes_bytes, "turtle", "SHACL shapes")
        if bundle.shapes_bytes is not None
        else Graph()
    )

    concept_iris = sorted(
        {
            str(s)
            for t in (OWL.Class, SKOS.Concept, RDFS.Class)
            for s in g.subjects(RDF.type, t)
            if isinstance(s, URIRef) and not _ignored(str(s))
        }
    )
    concept_set = set(concept_iris)

    # Hierarchy (FR-ONT-02 e): skos:broader, inverse skos:narrower, named rdfs:subClassOf.
    parents: dict[str, set[str]] = defaultdict(set)
    for iri in concept_iris:
        node = URIRef(iri)
        for p in (SKOS.broader, RDFS.subClassOf):
            for o in g.objects(node, p):
                if isinstance(o, URIRef) and str(o) in concept_set and str(o) != iri:
                    parents[iri].add(str(o))
        for o in g.objects(node, SKOS.narrower):
            if isinstance(o, URIRef) and str(o) in concept_set and str(o) != iri:
                parents[str(o)].add(iri)
    parent_edges = {k: sorted(v) for k, v in parents.items()}
    child_edges: dict[str, list[str]] = defaultdict(list)
    for child, ps in parent_edges.items():
        for p in ps:
            child_edges[p].append(child)
    child_edges = {k: sorted(v) for k, v in child_edges.items()}

    # Labels, for resolving overrides given as labels.
    label_index: dict[str, set[str]] = defaultdict(set)
    for iri in concept_iris:
        for p in (SKOS.prefLabel, SKOS.altLabel, RDFS.label):
            for lit in _literals(g, URIRef(iri), p):
                label_index[str(lit).strip().lower()].add(iri)
    by_label = {k: sorted(v) for k, v in label_index.items()}

    unknown: list[str] = []

    def resolve(ref: str) -> str | None:
        iri = _resolve_iri(ref, concept_set, by_label)
        if iri is None:
            unknown.append(ref)
        return iri

    excluded = {i for i in (resolve(r) for r in overrides.excluded_classes) if i}
    thresholds = {i: v for r, v in overrides.thresholds.items() if (i := resolve(r))}
    local_syn: dict[str, list[str]] = defaultdict(list)
    for r, syns in overrides.local_synonyms.items():
        if (i := resolve(r)) is not None:
            local_syn[i].extend(syns)
    if unknown:
        raise ValidationError(
            f"overrides reference unknown concepts: {sorted(set(unknown))}",
            hint="Use concept IRIs or exact labels from the ontology (see the profile resource).",
            details={"unknown": sorted(set(unknown))},
        )
    stop = {t.strip().lower() for t in overrides.stop_terms}

    concepts: list[ConceptEntry] = []
    for iri in concept_iris:
        if iri in excluded:
            continue
        node = URIRef(iri)
        pref = _literals(g, node, SKOS.prefLabel)
        alt = _literals(g, node, SKOS.altLabel)
        rdfs_label = _literals(g, node, RDFS.label)
        patterns: dict[tuple[str, str | None], Pattern] = {}

        unmatchable: set[str] = set()

        def add(
            text: str,
            lang: str | None,
            kind: PatternKind,
            patterns: dict[tuple[str, str | None], Pattern] = patterns,
            unmatchable: set[str] = unmatchable,
        ) -> None:
            text = text.strip()
            if not text:
                return
            if len(text) < MIN_LABEL_LENGTH:
                unmatchable.add(text)
                return
            exact_case = len(text) <= SHORT_LABEL_LENGTH or (text.isupper() and len(text) > 1)
            for variant in [text.lower()] if exact_case else _variants(text, lang):
                if variant in stop:
                    continue
                key = (variant, lang)
                v_kind: PatternKind = kind if variant == text.lower() else "variant"
                if key not in patterns:
                    patterns[key] = Pattern(
                        text=text,
                        lower=variant,
                        lang=lang,
                        kind=v_kind,
                        case_sensitive=exact_case,
                    )

        for lit in pref:
            add(str(lit), lit.language, "pref")
        for lit in rdfs_label:
            add(str(lit), lit.language, "label")
        for lit in alt:
            add(str(lit), lit.language, "alt")
        for syn in sorted(local_syn.get(iri, [])):
            add(syn, None, "local")
        pref_label = _first_text(g, node, SKOS.prefLabel, RDFS.label)
        concepts.append(
            ConceptEntry(
                iri=iri,
                pref_label=pref_label,
                labels=_by_lang([*pref, *rdfs_label]),
                alt_labels=_by_lang(alt),
                definition=_first_text(g, node, SKOS.definition, RDFS.comment),
                fqn=_first_text(g, node, OM_FQN),
                patterns=sorted(patterns.values(), key=lambda p: (p.lower, p.lang or "", p.kind)),
                unmatchable_labels=sorted(unmatchable),
                parents=parent_edges.get(iri, []),
                ancestors=[
                    a for a in _closure(parent_edges.get(iri, []), parent_edges) if a != iri
                ],
                threshold=thresholds.get(iri),
            )
        )

    # A generated variant must never shadow a real label of another concept
    # (e.g. the plural of "Vitola" is the label of "Vitolas").
    real_owner: dict[str, set[str]] = defaultdict(set)
    for c in concepts:
        for p in c.patterns:
            if p.kind != "variant":
                real_owner[p.lower].add(c.iri)
    concepts = [
        c.model_copy(
            update={
                "patterns": [
                    p
                    for p in c.patterns
                    if p.kind != "variant" or not (real_owner.get(p.lower, set()) - {c.iri})
                ]
            }
        )
        for c in concepts
    ]

    def expand(classes: list[str]) -> list[str]:
        return sorted(c for c in _closure(classes, child_edges) if c not in excluded)

    relations: list[RelationEntry] = []
    for s in sorted({s for s in g.subjects(RDF.type, OWL.ObjectProperty) if isinstance(s, URIRef)}):
        iri = str(s)
        if _ignored(iri):
            continue
        domain, rng = _named(g, s, RDFS.domain), _named(g, s, RDFS.range)
        inverse = _named(g, s, OWL.inverseOf)
        relations.append(
            RelationEntry(
                iri=iri,
                label=_first_text(g, s, RDFS.label, SKOS.prefLabel) or _local_name(iri),
                description=_first_text(g, s, RDFS.comment, SKOS.definition),
                domain=domain,
                range=rng,
                domain_expanded=expand(domain),
                range_expanded=expand(rng),
                symmetric=(s, RDF.type, OWL.SymmetricProperty) in g,
                inverse=inverse[0] if inverse else None,
            )
        )

    values: list[ValueExtractor] = []
    for s in sorted(
        {s for s in g.subjects(RDF.type, OWL.DatatypeProperty) if isinstance(s, URIRef)}
    ):
        iri = str(s)
        if _ignored(iri):
            continue
        domain = _named(g, s, RDFS.domain)
        rng = _named(g, s, RDFS.range)
        values.append(
            ValueExtractor(
                iri=iri,
                label=_first_text(g, s, RDFS.label, SKOS.prefLabel) or _local_name(iri),
                description=_first_text(g, s, RDFS.comment, SKOS.definition),
                domain=domain,
                domain_expanded=expand(domain),
                datatype=rng[0] if rng else None,
                unit=_first_text(g, s, QUDT.unit),
                functional=(s, RDF.type, OWL.FunctionalProperty) in g,
            )
        )

    rules = ValidationRules(
        cardinality=_cardinality(g, concept_iris),
        functional_properties=sorted(
            str(s) for s in g.subjects(RDF.type, OWL.FunctionalProperty) if isinstance(s, URIRef)
        ),
        disjoint=_disjoint(g),
        shapes=_shapes(shapes),
    )
    body = ProfileBody(
        compiler_version=COMPILER_VERSION,
        ontology_sha256=bundle.ontology_sha256,
        shapes_sha256=bundle.shapes_sha256,
        overrides=Overrides(
            thresholds=dict(sorted(overrides.thresholds.items())),
            excluded_classes=sorted(overrides.excluded_classes),
            local_synonyms={k: sorted(v) for k, v in sorted(overrides.local_synonyms.items())},
            stop_terms=sorted(overrides.stop_terms),
        ),
        concepts=concepts,
        relations=relations,
        values=values,
        rules=rules,
    )
    return Profile(
        profile_hash=hash_body(body),
        source=SourceInfo(
            name=bundle.source_name,
            kind=bundle.kind,
            release=bundle.release,
            locator=bundle.locator,
            ontology_sha256=bundle.ontology_sha256,
            shapes_sha256=bundle.shapes_sha256,
        ),
        body=body,
        quality=quality_report(body),
    )


def canonical_json(body: ProfileBody) -> str:
    return json.dumps(
        body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def hash_body(body: ProfileBody) -> str:
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def _int(node: Node | None) -> int | None:
    if isinstance(node, Literal):
        try:
            return int(node.toPython())  # pyright: ignore[reportArgumentType]
        except (TypeError, ValueError):
            return None
    return None


def _float(node: Node | None) -> float | None:
    if isinstance(node, Literal):
        try:
            return float(node.toPython())  # pyright: ignore[reportArgumentType]
        except (TypeError, ValueError):
            return None
    return None


def _cardinality(g: Graph, concept_iris: list[str]) -> list[CardinalityRule]:
    out: set[CardinalityRule] = set()
    for iri in concept_iris:
        for r in g.objects(URIRef(iri), RDFS.subClassOf):
            if not isinstance(r, BNode) or (r, RDF.type, OWL.Restriction) not in g:
                continue
            prop = g.value(r, OWL.onProperty)
            if not isinstance(prop, URIRef):
                continue
            exact = _int(g.value(r, OWL.cardinality)) or _int(g.value(r, OWL.qualifiedCardinality))
            lo = _int(g.value(r, OWL.minCardinality)) or _int(
                g.value(r, OWL.minQualifiedCardinality)
            )
            hi = _int(g.value(r, OWL.maxCardinality)) or _int(
                g.value(r, OWL.maxQualifiedCardinality)
            )
            if exact is not None:
                lo = hi = exact
            if lo is None and hi is None:
                continue
            out.add(CardinalityRule(cls=iri, property=str(prop), min=lo, max=hi))
    return sorted(out, key=lambda c: (c.cls, c.property))


def _disjoint(g: Graph) -> list[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for a, b in g.subject_objects(OWL.disjointWith):
        if isinstance(a, URIRef) and isinstance(b, URIRef):
            pairs.add(tuple(sorted((str(a), str(b)))))  # type: ignore[arg-type]
    for node in g.subjects(RDF.type, OWL.AllDisjointClasses):
        members_node = g.value(node, OWL.members)
        if members_node is None:
            continue
        members = sorted(str(m) for m in g.items(members_node) if isinstance(m, URIRef))
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                pairs.add((a, b))
    return sorted(pairs)


def _shapes(shapes: Graph) -> list[ShapeRule]:
    out: list[ShapeRule] = []
    for shape in sorted(
        {s for s in shapes.subjects(RDF.type, SH.NodeShape) if isinstance(s, URIRef | BNode)},
        key=str,
    ):
        props: list[ShapeProperty] = []
        for ps in shapes.objects(shape, SH.property):
            path = shapes.value(ps, SH.path)
            if not isinstance(path, URIRef):
                continue
            dt = shapes.value(ps, SH.datatype)
            cls = shapes.value(ps, SH["class"])
            pattern = shapes.value(ps, SH.pattern)
            props.append(
                ShapeProperty(
                    path=str(path),
                    min_count=_int(shapes.value(ps, SH.minCount)),
                    max_count=_int(shapes.value(ps, SH.maxCount)),
                    datatype=str(dt) if dt is not None else None,
                    cls=str(cls) if cls is not None else None,
                    pattern=str(pattern) if pattern is not None else None,
                    min_inclusive=_float(shapes.value(ps, SH.minInclusive)),
                    max_inclusive=_float(shapes.value(ps, SH.maxInclusive)),
                )
            )
        out.append(
            ShapeRule(
                shape=str(shape) if isinstance(shape, URIRef) else "_:anonymous",
                target_classes=_named(shapes, shape, SH.targetClass),
                properties=sorted(props, key=lambda p: p.model_dump_json()),
            )
        )
    return out


def quality_report(body: ProfileBody) -> QualityReport:
    """FR-ONT-04: what limits how well this ontology can guide extraction."""

    def issues(items: Iterable[str]) -> QualityIssueList:
        items = sorted(items)
        return QualityIssueList(count=len(items), items=items)

    no_label = issues(c.iri for c in body.concepts if not c.labels)
    no_def = issues(c.iri for c in body.concepts if not c.definition)
    no_syn = issues(c.iri for c in body.concepts if not c.alt_labels)
    rel_gaps = issues(r.iri for r in body.relations if not r.domain or not r.range)
    val_gaps = issues(v.iri for v in body.values if not v.domain)
    owners: dict[str, set[str]] = defaultdict(set)
    for c in body.concepts:
        for p in c.patterns:
            if p.kind != "variant":
                owners[p.lower].add(c.iri)
    ambiguous = {k: sorted(v) for k, v in sorted(owners.items()) if len(v) > 1}
    unmatchable = {c.iri: c.unmatchable_labels for c in body.concepts if c.unmatchable_labels}
    n = max(len(body.concepts), 1)
    weak_share = (no_label.count + no_def.count) / n
    if (
        no_label.count
        or weak_share > 0.5
        or (body.relations and rel_gaps.count == len(body.relations))
    ):
        level = "weak"
    elif weak_share > 0.1 or rel_gaps.count or ambiguous or no_syn.count / n > 0.8:
        level = "fair"
    else:
        level = "good"
    return QualityReport(
        concepts=len(body.concepts),
        relations=len(body.relations),
        values=len(body.values),
        classes_without_label=no_label,
        classes_without_definition=no_def,
        concepts_without_synonyms=no_syn,
        object_properties_without_domain_range=rel_gaps,
        datatype_properties_without_domain=val_gaps,
        ambiguous_labels=ambiguous,
        unmatchable_labels=unmatchable,
        level=level,
    )
