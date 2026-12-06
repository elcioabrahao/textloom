"""Accepted candidates as an ontology patch in SKOS / Turtle (FR-OUT-09, ADR 0029).

The patch lets the reviewed vocabulary reach any ontology without Lakeloom: open it in an
ontology editor, merge it into the source file, or commit it next to the Git release.

- a new term -> a ``skos:Concept`` with ``skos:prefLabel`` (tagged with the language of the
  document it was found in, when known) and ``skos:broader`` its parent;
- a synonym -> ``skos:altLabel`` on the existing concept;
- a hierarchy link -> ``skos:broader``; an association -> ``skos:related``.

New concepts get IRIs in the ontology's own namespace (the most common one among its
concepts), with the label percent-encoded so any script works. Every change carries a
``skos:editorialNote`` with the candidate id and the passage it came from; definitions are
never written (FR-CAN-05). The patch itself is an ``owl:Ontology`` with PROV-O provenance.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from urllib.parse import quote

from rdflib import DCTERMS, OWL, RDF, RDFS, Graph, Literal, URIRef
from rdflib.namespace import PROV, SKOS, XSD

from textloom.candidates.model import Candidate
from textloom.ontology.profile import Profile

_NS = re.compile(r"^(.*[#/])[^#/]*$")


def ontology_namespace(profile: Profile, fallback: str) -> str:
    """The namespace most of the ontology's concepts share."""
    spaces = Counter(m.group(1) for c in profile.body.concepts if (m := _NS.match(c.iri)))
    return spaces.most_common(1)[0][0] if spaces else fallback


def new_concept_iri(namespace: str, label: str) -> str:
    return namespace + quote(" ".join(label.split()), safe="")


def _note(c: Candidate) -> str:
    ev = c.evidence[0] if c.evidence else None
    where = (
        f"{ev.document} (page {ev.page}, characters {ev.start}-{ev.end})" if ev else "no passage"
    )
    return f"Textloom candidate {c.key} ({c.kind}), accepted by a reviewer; found in {where}."


def ontology_patch(
    candidates: Sequence[Candidate],
    profile: Profile,
    *,
    workspace: str,
    job_id: str,
    fallback_namespace: str,
    languages: Mapping[str, str] | None = None,
) -> tuple[Graph, dict[str, int]]:
    """Build the patch graph and counts by kind. ``languages`` maps document URI -> language."""
    languages = languages or {}
    ns = ontology_namespace(profile, fallback_namespace)
    known = {c.iri for c in profile.body.concepts}
    g = Graph()
    g.bind("skos", SKOS)
    g.bind("prov", PROV)
    g.bind("dcterms", DCTERMS)
    patch = URIRef(f"urn:textloom:{workspace}:patch:{job_id}")
    g.add((patch, RDF.type, OWL.Ontology))
    g.add((patch, RDFS.label, Literal(f"Vocabulary accepted in Textloom workspace {workspace}")))
    g.add((patch, DCTERMS.created, Literal(datetime.now(UTC).date(), datatype=XSD.date)))
    g.add((patch, PROV.wasGeneratedBy, URIRef(f"urn:textloom:job:{job_id}")))
    g.add(
        (
            patch,
            RDFS.comment,
            Literal(
                "Changes reviewed by a person in Textloom: new concepts, synonyms, broader and "
                "related links. Merge it into the ontology source; definitions are left to "
                "the specialist."
            ),
        )
    )
    counts: Counter[str] = Counter()

    def label(c: Candidate) -> Literal:
        doc = c.evidence[0].document if c.evidence else None
        lang = languages.get(doc) if doc else None
        return Literal(c.label, lang=lang) if lang and lang != "unknown" else Literal(c.label)

    def ref(value: str | None) -> URIRef | None:
        if not value:
            return None
        if value in known or value.startswith(("http://", "https://", "urn:")):
            return URIRef(value)
        return URIRef(new_concept_iri(ns, value))  # a parent that is itself new

    for c in candidates:
        note = Literal(_note(c))
        if c.kind == "term" and c.concept is None:
            node = URIRef(new_concept_iri(ns, c.label))
            g.add((node, RDF.type, SKOS.Concept))
            g.add((node, SKOS.prefLabel, label(c)))
            parent = ref(c.parent)
            if parent is not None:
                g.add((node, SKOS.broader, parent))
            g.add((node, SKOS.editorialNote, note))
            if c.evidence:
                g.add((node, PROV.wasDerivedFrom, URIRef(c.evidence[0].document)))
        elif c.kind == "synonym" and c.concept:
            node = URIRef(c.concept)
            g.add((node, SKOS.altLabel, label(c)))
            g.add((node, SKOS.editorialNote, note))
        elif c.kind == "broader":
            child = ref(c.concept) or ref(c.label)
            parent = ref(c.parent)
            if child is None or parent is None:
                continue
            g.add((child, SKOS.broader, parent))
            g.add((child, SKOS.editorialNote, note))
        elif c.kind == "related" and c.concept and c.other:
            g.add((URIRef(c.concept), SKOS.related, URIRef(c.other)))
            g.add((URIRef(c.concept), SKOS.editorialNote, note))
        else:
            continue
        counts[c.kind] += 1
    return g, dict(counts)
