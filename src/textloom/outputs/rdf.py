"""Facts as RDF: Turtle and JSON-LD with PROV-O provenance and W3C Web Annotation evidence
(FR-OUT-01, FR-LIC-02).

Valid facts are asserted as plain triples. Every exported fact, valid or not, also has an
``oa:Annotation`` whose body is the statement (``rdf:Statement``) and whose target is the
document with a ``TextPositionSelector`` (character offsets) and a ``TextQuoteSelector``
(exact text, prefix, suffix). The annotation is ``prov:wasGeneratedBy`` the job activity and
``prov:wasDerivedFrom`` the document. The activity records the models used and their licences.
A person's decision on a fact (ADR 0029) is ``tl:reviewDecision``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any, cast

from rdflib import RDF, XSD, BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import PROV

from textloom.pipeline.model import Fact

OA = Namespace("http://www.w3.org/ns/oa#")
TL = Namespace("https://github.com/elcioabrahao/textloom/ns#")
_BASE_CONTEXT: dict[str, Any] = {
    "oa": str(OA),
    "prov": str(PROV),
    "tl": str(TL),
    "rdf": str(RDF),
    "xsd": str(XSD),
}


def _object(f: Fact) -> URIRef | Literal:
    if f.object_is_literal:
        return Literal(f.object, datatype=URIRef(f.datatype) if f.datatype else None)
    return URIRef(f.object)


def facts_graph(
    facts: Iterable[Fact],
    *,
    job_id: str,
    workspace: str,
    profile_hash: str,
    models: list[dict[str, Any]] | None = None,
    include: tuple[str, ...] = ("valid",),
    decisions: dict[str, str] | None = None,
) -> Graph:
    g = Graph()
    for prefix, ns in (("oa", OA), ("prov", PROV), ("tl", TL)):
        g.bind(prefix, ns)
    activity = URIRef(f"urn:textloom:job:{job_id}")
    g.add((activity, RDF.type, PROV.Activity))
    g.add((activity, TL.workspace, Literal(workspace)))
    g.add((activity, TL.profileHash, Literal(profile_hash)))
    for m in models or []:
        node = URIRef(f"urn:textloom:model:{m['hub_id']}@{m['revision']}")
        g.add((activity, PROV.used, node))
        g.add((node, RDF.type, PROV.Entity))
        g.add((node, TL.licence, Literal(m["licence"])))
        if m.get("opt_in"):
            g.add((node, TL.licenceOptIn, Literal(True)))
    for f in facts:
        if f.status not in include:
            continue
        s, p, o = URIRef(f.subject), URIRef(f.predicate), _object(f)
        if f.status == "valid":
            g.add((s, p, o))
        ann = URIRef(f"urn:textloom:fact:{f.id}")
        stmt = URIRef(f"urn:textloom:fact:{f.id}#statement")
        g.add((ann, RDF.type, OA.Annotation))
        g.add((ann, OA.motivatedBy, OA.identifying))
        g.add((ann, OA.hasBody, stmt))
        g.add((stmt, RDF.type, RDF.Statement))
        g.add((stmt, RDF.subject, s))
        g.add((stmt, RDF.predicate, p))
        g.add((stmt, RDF.object, o))
        g.add((ann, PROV.wasGeneratedBy, activity))
        g.add((ann, TL.confidence, Literal(round(f.confidence, 6), datatype=XSD.decimal)))
        g.add((ann, TL.status, Literal(f.status)))
        for e in f.extractors:
            g.add((ann, TL.extractor, Literal(e)))
        if f.violated_rule:
            g.add((ann, TL.violatedRule, Literal(f.violated_rule)))
        if f.ai_adjudicated:
            g.add((ann, TL.aiAdjudicated, Literal(True)))
        if decisions and f.id in decisions:  # a person decided (ADR 0029)
            g.add((ann, TL.reviewDecision, Literal(decisions[f.id])))
        for i, ev in enumerate(f.evidence):
            doc = URIRef(ev.document)
            target = URIRef(f"urn:textloom:fact:{f.id}#target-{i}")
            g.add((ann, PROV.wasDerivedFrom, doc))
            g.add((ann, OA.hasTarget, target))
            g.add((target, OA.hasSource, doc))
            g.add((target, TL.sha256, Literal(ev.sha256)))
            if ev.page is not None:
                g.add((target, TL.page, Literal(ev.page, datatype=XSD.integer)))
            pos, quote = BNode(), BNode()
            g.add((target, OA.hasSelector, pos))
            g.add((pos, RDF.type, OA.TextPositionSelector))
            g.add((pos, OA.start, Literal(ev.start, datatype=XSD.nonNegativeInteger)))
            g.add((pos, OA.end, Literal(ev.end, datatype=XSD.nonNegativeInteger)))
            g.add((target, OA.hasSelector, quote))
            g.add((quote, RDF.type, OA.TextQuoteSelector))
            g.add((quote, OA.exact, Literal(ev.exact)))
            g.add((quote, OA.prefix, Literal(ev.prefix)))
            g.add((quote, OA.suffix, Literal(ev.suffix)))
    return g


def to_turtle(g: Graph) -> str:
    return g.serialize(format="turtle")


def to_jsonld(g: Graph, ontology_context: bytes | None = None) -> str:
    """JSON-LD using the ontology's context (FR-OUT-01) merged with oa/prov/tl prefixes."""
    context: dict[str, Any] = dict(_BASE_CONTEXT)
    if ontology_context:
        try:
            raw = cast(object, json.loads(ontology_context))
            if isinstance(raw, dict):
                raw_d = cast(dict[str, Any], raw)
                ctx_obj = cast(object, raw_d.get("@context", raw_d))
                if isinstance(ctx_obj, dict):
                    context.update(cast(dict[str, Any], ctx_obj))
        except json.JSONDecodeError:
            pass
    return g.serialize(format="json-ld", context=context, indent=2)
