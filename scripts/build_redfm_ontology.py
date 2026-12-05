"""Build the multilingual benchmark ontology for RED^fm (ADR 0028).

The ontology has RED^fm's 32 relations (Wikidata properties) and one class per RED^fm entity
type. Labels, aliases and descriptions come from Wikidata (CC0) in the ten benchmark
languages. Domains and ranges come from RED^fm's *train* split (de, en, es, fr, it): every
entity type with at least ``--min-share`` of a relation's subjects (objects). Several classes
mean "any of them" (the profile compiler's reading, as in the Text2KGBench converter).
``inception`` (P571), whose objects are all dates, is a datatype property with range
``xsd:date``.

The output, ``benchmarks/ontologies/redfm-wikidata.ttl``, is committed: it holds Wikidata
labels (CC0) and type statistics, no benchmark text.

Usage::

    uv run python benchmarks/fetch_redfm.py
    uv run python scripts/build_redfm_ontology.py --data benchmarks/data/redfm/eae75dc9bde1
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, SKOS

LANGUAGES = ("ar", "de", "en", "es", "fr", "hi", "it", "ru", "uk", "zh")
BASE = Namespace("https://textloom.invalid/redfm/")
WD = "http://www.wikidata.org/entity/"
# RED^fm entity type -> Wikidata class whose labels name it.
TYPE_CLASSES = {
    "PER": "Q5",  # human
    "LOC": "Q2221906",  # geographic location
    "ORG": "Q43229",  # organization
    "MEDIA": "Q17537576",  # creative work
    "EVE": "Q1656682",  # event
    "Concept": "Q151885",  # concept
    "MISC": "Q488383",  # object
    "CEL": "Q6999",  # astronomical object
    "DIS": "Q12136",  # disease
    "TIME": "Q186408",  # point in time
}
LITERAL_TYPES = {"DATE": XSD.date, "NUMBER": XSD.decimal}


def domains_and_ranges(
    data: Path, min_share: float
) -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    labels: dict[str, str] = {}
    subj: dict[str, Counter[str]] = defaultdict(Counter)
    obj: dict[str, Counter[str]] = defaultdict(Counter)
    for path in sorted(data.glob("train.*.jsonl")):
        for line in path.open(encoding="utf-8"):
            for r in json.loads(line)["relations"]:
                pid = r["predicate"]["uri"]
                labels[pid] = r["predicate"]["surfaceform"]
                subj[pid][r["subject"]["type"]] += 1
                obj[pid][r["object"]["type"]] += 1

    def keep(c: Counter[str]) -> list[str]:
        n = sum(c.values())
        return sorted(t for t, k in c.items() if k / n >= min_share and t != "UNK")

    return labels, {p: keep(c) for p, c in subj.items()}, {p: keep(c) for p, c in obj.items()}


def wikidata(ids: list[str]) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    langs = "|".join((*LANGUAGES, "zh-hans", "zh-cn"))
    for i in range(0, len(ids), 50):
        q = urllib.parse.urlencode(
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[i : i + 50]),
                "props": "labels|aliases|descriptions",
                "languages": langs,
                "format": "json",
            }
        )
        req = urllib.request.Request(
            f"https://www.wikidata.org/w/api.php?{q}",
            headers={"User-Agent": "textloom-benchmark-builder/0.1"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            out.update(json.load(resp)["entities"])
    return out


def _pick(values: dict[str, object], lang: str) -> object | None:
    for key in (lang, "zh-hans", "zh-cn") if lang == "zh" else (lang,):
        if key in values:
            return values[key]
    return None


def _add_labels(g: Graph, node: URIRef, entity: dict[str, object], label_pred: URIRef) -> None:
    labels = entity.get("labels", {})
    aliases = entity.get("aliases", {})
    descriptions = entity.get("descriptions", {})
    assert isinstance(labels, dict)
    assert isinstance(aliases, dict)
    assert isinstance(descriptions, dict)
    for lang in LANGUAGES:
        label = _pick(labels, lang)
        if isinstance(label, dict):
            g.add((node, label_pred, Literal(label["value"], lang=lang)))
        for alias in _pick(aliases, lang) or []:  # type: ignore[union-attr]
            g.add((node, SKOS.altLabel, Literal(alias["value"], lang=lang)))
        desc = _pick(descriptions, lang)
        if isinstance(desc, dict):
            g.add((node, SKOS.definition, Literal(desc["value"], lang=lang)))


def build(data: Path, min_share: float) -> Graph:
    labels, domains, ranges = domains_and_ranges(data, min_share)
    pids = sorted(labels, key=lambda p: int(p[1:]))
    entities = wikidata(pids + sorted(set(TYPE_CLASSES.values())))
    g = Graph()
    g.bind("skos", SKOS)
    g.bind("rf", BASE)
    onto = URIRef(str(BASE))
    g.add((onto, RDF.type, OWL.Ontology))
    g.add(
        (
            onto,
            DCTERMS.description,
            Literal(
                "Benchmark ontology for RED^fm: 32 Wikidata properties and one class per RED^fm "
                "entity type; labels from Wikidata (CC0); domains and ranges from RED^fm train "
                f"type shares >= {min_share}. Built by scripts/build_redfm_ontology.py.",
                lang="en",
            ),
        )
    )
    classes: dict[str, URIRef] = {}
    for rtype, qid in TYPE_CLASSES.items():
        node = BASE["class/" + rtype]
        classes[rtype] = node
        g.add((node, RDF.type, OWL.Class))
        g.add((node, RDF.type, SKOS.Concept))
        g.add((node, SKOS.exactMatch, URIRef(WD + qid)))
        _add_labels(g, node, entities[qid], SKOS.prefLabel)
    for pid in pids:
        node = BASE["prop/" + pid]
        literal = next((LITERAL_TYPES[t] for t in ranges[pid] if t in LITERAL_TYPES), None)
        g.add((node, RDF.type, OWL.DatatypeProperty if literal else OWL.ObjectProperty))
        g.add((node, SKOS.exactMatch, URIRef(WD + pid)))
        _add_labels(g, node, entities[pid], RDFS.label)
        for t in domains[pid]:
            if t in classes:
                g.add((node, RDFS.domain, classes[t]))
        if literal is not None:
            g.add((node, RDFS.range, literal))
        else:
            for t in ranges[pid]:
                if t in classes:
                    g.add((node, RDFS.range, classes[t]))
    return g


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--min-share", type=float, default=0.1)
    parser.add_argument(
        "--out", type=Path, default=Path("benchmarks/ontologies/redfm-wikidata.ttl")
    )
    args = parser.parse_args()
    g = build(args.data, args.min_share)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(g.serialize(format="turtle"), encoding="utf-8")
    print(args.out, len(g))


if __name__ == "__main__":
    main()
