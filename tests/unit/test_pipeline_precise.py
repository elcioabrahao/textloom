"""FR-EXT-01..05, FR-EXT-07, FR-VAL-01..03 with the ``precise`` preset (spaCy only)."""

from __future__ import annotations

import asyncio
import functools
import hashlib
from pathlib import Path
from typing import Any

import pytest
from rdflib import Graph, Namespace

from tests.conftest import DOCS, SLICE, SLICE_SHAPES, iri
from textloom.config import LicencePolicy
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import FileLoader
from textloom.ontology.profile import Profile
from textloom.outputs.rdf import facts_graph, to_jsonld, to_turtle
from textloom.pipeline.presets import PRESETS
from textloom.pipeline.runtime import Context, ModelLoader, Pipeline
from textloom.stages.parse_text import parse_text

NS = "urn:textloom:test:entity/"


@functools.cache
def _profile_and_shapes() -> tuple[Profile, str]:
    b = asyncio.run(FileLoader("t", str(SLICE), shapes_uri=str(SLICE_SHAPES)).load())
    assert b.shapes_bytes is not None
    return compile_profile(b), b.shapes_bytes.decode()


@pytest.fixture(scope="module")
def profile_and_shapes() -> tuple[Profile, str]:
    return _profile_and_shapes()


@pytest.fixture(scope="module")
def pipe() -> Pipeline:
    p = PRESETS["precise"]
    loader = ModelLoader(LicencePolicy(), Path.home() / ".cache/textloom/models")
    return Pipeline.build(p.stages, p.thresholds, loader, p.options)


def run(
    pipe: Pipeline, ps: tuple[Profile, str], name: str | None = None, text: str | None = None
) -> Context:
    data = (DOCS / f"{name}.txt").read_bytes() if name else (text or "").encode()
    doc = parse_text(
        data,
        uri=f"file:///{name or 'passage'}.txt",
        sha256=hashlib.sha256(data).hexdigest(),
        media_type="text/plain",
    )
    return pipe.run(doc, ps[0], NS, ps[1])


def test_fr_ext_02_lexical_mentions_match_gold(
    pipe: Pipeline, profile_and_shapes: Any, gold: dict[str, Any]
) -> None:
    for name, expected in gold["documents"].items():
        ctx = run(pipe, profile_and_shapes, name)
        found = {(m.start, m.iri) for m in ctx.mentions}
        for g in expected["mentions"]:
            assert (g["start"], iri(g["concept"])) in found, (name, g)


def test_fr_ext_05_values_follow_gold_or_are_rejected_with_a_rule(
    pipe: Pipeline, profile_and_shapes: Any, gold: dict[str, Any]
) -> None:
    """Gold values are found; the ones the ontology does not allow are rejected with the rule
    (Robusto is not a subclass of Vitola in the cigars model: a known ontology gap)."""
    for name, expected in gold["documents"].items():
        ctx = run(pipe, profile_and_shapes, name)
        by = {
            (f.predicate.rsplit("/", 1)[-1], float(f.object)): f
            for f in ctx.facts
            if f.kind == "datatype_property"
        }
        for g in expected.get("values", []):
            key = (g["property"], float(g["value"]))
            assert key in by, (name, g)
            f = by[key]
            assert f.evidence  # FR-VAL-03
            assert f.evidence[0].exact
            if f.status == "rejected":
                assert f.violated_rule


def test_fr_val_01_cardinality_and_domain(pipe: Pipeline, profile_and_shapes: Any) -> None:
    ctx = run(pipe, profile_and_shapes, "04-humidors")
    cap = [f for f in ctx.facts if f.predicate.endswith("Humidor.capacity")]
    assert sorted(f.status for f in cap) == ["rejected", "valid"]
    assert next(f for f in cap if f.status == "rejected").violated_rule.startswith(
        "max_cardinality"
    )
    ctx = run(pipe, profile_and_shapes, "03-curing")
    months = [f for f in ctx.facts if f.predicate.endswith("Aging.months")]
    assert {f.object for f in months} == {"18", "24"}
    assert all(f.subject == iri("Aging") and f.status == "valid" for f in months)


def test_fr_ext_05_non_integer_value_is_not_bound_to_integer_property(
    pipe: Pipeline, profile_and_shapes: Any
) -> None:
    """Aging.months is xsd:integer: 18.5 months is never bound."""
    ctx = run(
        pipe,
        profile_and_shapes,
        text="Aging\n\nAging (or ageing) lasts 18.5 months in the best rooms.",
    )
    months = [f for f in ctx.facts if f.predicate.endswith("Aging.months")]
    assert months == []  # 18.5 is not an integer: never bound (datatype check)


def test_fr_ext_09_runs_are_deterministic(pipe: Pipeline, profile_and_shapes: Any) -> None:
    a = run(pipe, profile_and_shapes, "01-vitolas")
    b = run(pipe, profile_and_shapes, "01-vitolas")
    assert [f.model_dump() for f in a.facts] == [f.model_dump() for f in b.facts]


def test_fr_out_01_rdf_with_prov_and_web_annotation(
    pipe: Pipeline, profile_and_shapes: Any
) -> None:
    ctx = run(pipe, profile_and_shapes, "03-curing")
    g = facts_graph(
        ctx.facts,
        job_id="job_1",
        workspace="ws",
        profile_hash="h",
        models=[{"hub_id": "spacy/en_core_web_sm", "revision": "3.8.0", "licence": "MIT"}],
        include=("valid", "rejected"),
    )
    oa = Namespace("http://www.w3.org/ns/oa#")
    parsed = Graph().parse(data=to_turtle(g), format="turtle")
    assert (None, oa.hasSelector, None) in parsed
    starts = {int(o) for o in parsed.objects(None, oa.start)}
    assert any(f.evidence[0].start in starts for f in ctx.facts)
    months = Namespace("http://localhost:8000/ontology/cigars/")["Aging.months"]
    assert (None, months, None) in parsed  # valid facts are asserted
    Graph().parse(data=to_jsonld(g), format="json-ld")  # JSON-LD round-trips


SHAPE_MAX = """
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix cigars: <http://localhost:8000/ontology/cigars/> .
<urn:shape:humidor> a sh:NodeShape ;
    sh:targetClass cigars:Humidor ;
    sh:property [ sh:path cigars:Humidor.capacity ; sh:maxInclusive 1000 ] .
"""


def test_fr_val_01_shacl_rejects_with_the_constraint(
    pipe: Pipeline, profile_and_shapes: Any
) -> None:
    data = b"Keeping Cigars\n\nA walk-in humidor holds 5000 cigars."
    doc = parse_text(
        data, uri="file:///h.txt", sha256=hashlib.sha256(data).hexdigest(), media_type="text/plain"
    )
    ctx = pipe.run(doc, profile_and_shapes[0], NS, SHAPE_MAX)
    [cap] = [f for f in ctx.facts if f.predicate.endswith("Humidor.capacity")]
    assert cap.status == "rejected"
    assert cap.violated_rule == "shacl:MaxInclusiveConstraintComponent"
