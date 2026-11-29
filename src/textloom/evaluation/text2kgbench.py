"""Text2KGBench adapter (FR-EVAL-01; ADR 0012, ADR 0013).

Converts each benchmark ontology (JSON: concepts with ``qid``/``label``; relations with
``pid``/``label``/``domain``/``range``) into OWL/SKOS Turtle, so the normal profile compiler and
pipeline are used. Domain and range are concept QIDs (Wikidata-TekGen) or labels
(DBpedia-WebNLG). Literal ranges (number, string, Date, Year) become datatype properties; an
empty range means "any" (object property without ``rdfs:range``); a class label that is not
declared becomes a class; an unknown QID gives no constraint.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rdflib import RDF, RDFS, XSD, Graph, Literal, URIRef
from rdflib.namespace import OWL, SKOS

DATASETS = ("dbpedia_webnlg", "wikidata_tekgen")
LITERAL_RANGES = {"number": XSD.decimal, "string": XSD.string, "date": XSD.date, "year": XSD.gYear}


def base_iri(onto_id: str) -> str:
    return f"https://textloom.invalid/text2kgbench/{onto_id}/"


def prop_iri(onto_id: str, label: str) -> str:
    return base_iri(onto_id) + "prop/" + label.replace(" ", "_")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_") or "x"


@dataclass(frozen=True)
class Ontology:
    dataset: str
    id: str
    title: str
    concepts: list[dict[str, str]]
    relations: list[dict[str, str]]

    @property
    def relation_labels(self) -> list[str]:
        return sorted({r["label"] for r in self.relations})


@dataclass(frozen=True)
class Sentence:
    id: str
    text: str
    triples: list[tuple[str, str, str]]


def load_ontology(path: Path, dataset: str) -> Ontology:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return Ontology(
        dataset=dataset,
        id=str(raw["id"]),
        title=str(raw.get("title", "")),
        concepts=list(raw["concepts"]),
        relations=list(raw["relations"]),
    )


def to_turtle(onto: Ontology) -> bytes:
    g = Graph()
    base = base_iri(onto.id)
    g.bind("skos", SKOS)
    by_key: dict[str, URIRef] = {}

    def concept(label: str, key: str | None = None) -> URIRef:
        iri = URIRef(base + "class/" + _slug(label))
        if (iri, RDF.type, OWL.Class) not in g:
            g.add((iri, RDF.type, OWL.Class))
            g.add((iri, RDF.type, SKOS.Concept))
            g.add((iri, SKOS.prefLabel, Literal(label, lang="en")))
        by_key[label] = iri
        if key:
            by_key[key] = iri
        return iri

    for c in onto.concepts:
        concept(c["label"], c.get("qid"))

    def resolve(ref: str) -> URIRef | None:
        if not ref:
            return None
        if ref in by_key:
            return by_key[ref]
        if re.fullmatch(r"Q\d+", ref):
            return None  # unknown Wikidata class: no constraint
        return concept(ref)  # a class named but not declared

    for r in onto.relations:
        p = URIRef(prop_iri(onto.id, r["label"]))
        literal = LITERAL_RANGES.get(r["range"].lower()) if r["range"] else None
        g.add((p, RDF.type, OWL.DatatypeProperty if literal is not None else OWL.ObjectProperty))
        g.add((p, RDFS.label, Literal(r["label"], lang="en")))
        dom = resolve(r["domain"])
        if dom is not None:
            g.add((p, RDFS.domain, dom))
        if literal is not None:
            g.add((p, RDFS.range, literal))
        else:
            rng = resolve(r["range"])
            if rng is not None:
                g.add((p, RDFS.range, rng))
    return g.serialize(format="turtle").encode("utf-8")


def _id_key(sid: str) -> tuple[str, int]:
    m = re.search(r"_(\d+)$", sid)
    return (sid.rsplit("_", 1)[0], int(m.group(1)) if m else 0)


def load_sentences(path: Path) -> list[Sentence]:
    out: list[Sentence] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            triples = [(t["sub"], t["rel"], t["obj"]) for t in rec.get("triples", [])]
            out.append(Sentence(id=rec["id"], text=rec["sent"], triples=triples))
    return sorted(out, key=lambda s: _id_key(s.id))


def load_examples(path: Path, n: int = 2) -> list[dict[str, Any]]:
    """Few-shot examples for the llm-only baseline: the first ``n`` training records."""
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if "triples" in rec:
                triples = rec["triples"]
            else:  # Wikidata-TekGen train lines hold one triple
                triples = [
                    {"sub": rec["sub_label"], "rel": rec["rel_label"], "obj": rec["obj_label"]}
                ]
            out.append(
                {
                    "sentence": rec["sent"],
                    "triples": [
                        {"subject": t["sub"], "relation": t["rel"], "object": t["obj"]}
                        for t in triples
                    ],
                }
            )
            if len(out) >= n:
                break
    return out


@dataclass(frozen=True)
class Item:
    ontology: Ontology
    sentences: list[Sentence]
    examples: list[dict[str, Any]]


def iter_items(root: Path, subset: str = "ci", per_ontology: int = 7) -> Iterator[Item]:
    """Ontologies with their gold sentences. ``subset="ci"`` keeps the first ``per_ontology``
    sentences of every ontology (by id number): 29 x 7 = 203 sentences; ``"full"`` keeps all."""
    data = root / "data" if (root / "data").exists() else root
    for dataset in DATASETS:
        for onto_path in sorted(
            (data / dataset / "ontologies").glob("*_ontology.json"),
            key=lambda p: int(p.name.split("_", 1)[0]),
        ):
            onto = load_ontology(onto_path, dataset)
            stem = onto_path.name.removesuffix("_ontology.json")
            gold = data / dataset / "ground_truth" / f"ont_{stem}_ground_truth.jsonl"
            sentences = load_sentences(gold)
            if subset == "ci":
                sentences = sentences[:per_ontology]
            train = data / dataset / "train" / f"ont_{stem}_train.jsonl"
            yield Item(ontology=onto, sentences=sentences, examples=load_examples(train))
