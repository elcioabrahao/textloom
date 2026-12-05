"""FR-ONT-02..05: the profile compiler and its quality report."""

from __future__ import annotations

import asyncio
import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from rdflib import Graph

from tests.conftest import FULL, FULL_SHAPES, SLICE, SLICE_SHAPES, iri
from textloom.errors import ValidationError
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import FileLoader, OntologyBundle
from textloom.ontology.profile import Overrides


def _bundle(path=SLICE, shapes=SLICE_SHAPES) -> OntologyBundle:
    return asyncio.run(FileLoader("t", str(path), shapes_uri=str(shapes)).load())


def test_fr_ont_03_full_cigars_ontology_compiles_to_same_hash_twice() -> None:
    """M0 exit gate, part 2."""
    first = compile_profile(_bundle(FULL, FULL_SHAPES))
    second = compile_profile(_bundle(FULL, FULL_SHAPES))
    assert first.profile_hash == second.profile_hash
    assert first.body.concepts
    assert len(first.body.concepts) > 280


_SLICE_NT = Graph().parse(SLICE).serialize(format="nt").splitlines()


@settings(max_examples=10, deadline=None)
@given(st.randoms(use_true_random=False))
def test_fr_ont_03_profile_does_not_depend_on_triple_order(rnd: random.Random) -> None:
    lines = [ln for ln in _SLICE_NT if ln.strip()]
    rnd.shuffle(lines)
    shuffled = OntologyBundle(
        source_name="t",
        kind="file",
        locator="x",
        release=None,
        ontology_bytes="\n".join(lines).encode(),
        ontology_format="nt",
    )
    base = OntologyBundle(
        source_name="t",
        kind="file",
        locator="x",
        release=None,
        ontology_bytes="\n".join(_SLICE_NT).encode(),
        ontology_format="nt",
    )
    a = compile_profile(shuffled).body.model_dump(exclude={"ontology_sha256"})
    b = compile_profile(base).body.model_dump(exclude={"ontology_sha256"})
    assert a == b


def test_fr_ont_03_source_name_does_not_change_hash() -> None:
    b = _bundle()
    other = OntologyBundle(
        source_name="other",
        kind="git",
        locator="y",
        release="v1",
        ontology_bytes=b.ontology_bytes,
        ontology_format="turtle",
        shapes_bytes=b.shapes_bytes,
    )
    assert compile_profile(b).profile_hash == compile_profile(other).profile_hash


def test_fr_ont_02_labels_hierarchy_values_rules() -> None:
    p = compile_profile(_bundle())
    by = {c.iri: c for c in p.body.concepts}
    wrapper = by[iri("Wrapper")]
    assert {"wrapper", "capa", "cover leaf", "wrappers"} <= {x.lower for x in wrapper.patterns}
    assert wrapper.definition
    assert "outermost" in wrapper.definition
    assert by[iri("Robusto")].parents == [iri("Vitolas")]
    # plural of "Vitola" is not generated because it is the label of "Vitolas"
    assert "vitolas" not in {x.lower for x in by[iri("Vitola")].patterns}
    assert by[iri("Fermentation")].ancestors == [iri("Curing and Fermentation")]
    values = {v.label: v for v in p.body.values}
    assert values["ringGauge"].unit == "1/64 inch"
    assert values["lengthInches"].datatype == "http://www.w3.org/2001/XMLSchema#decimal"
    assert {(c.cls.rsplit("/", 1)[1], c.min, c.max) for c in p.body.rules.cardinality} >= {
        ("Vitola", 1, 1),
        ("Humidor", 1, 1),
    }
    assert any(s.properties for s in p.body.rules.shapes)
    assert [r.iri for r in p.body.relations] == ["https://open-metadata.org/ontology/relatedTo"]


def test_fr_ont_04_quality_report() -> None:
    slice_q = compile_profile(_bundle()).quality
    assert slice_q.object_properties_without_domain_range.items == [
        "https://open-metadata.org/ontology/relatedTo"
    ]
    assert slice_q.classes_without_definition.count == 0
    full_q = compile_profile(_bundle(FULL, FULL_SHAPES)).quality
    assert "pyramid" in full_q.ambiguous_labels
    assert full_q.level in ("weak", "fair")


def test_fr_ont_05_overrides_change_hash_and_patterns() -> None:
    b = _bundle()
    base = compile_profile(b)
    ov = Overrides(
        local_synonyms={"Maduro": ["black cigar"]},
        stop_terms=["connecticut"],
        excluded_classes=[iri("Humidor")],
        thresholds={"Robusto": 0.8},
    )
    p = compile_profile(b, ov)
    assert p.profile_hash != base.profile_hash
    by = {c.iri: c for c in p.body.concepts}
    assert "black cigar" in {x.lower for x in by[iri("Maduro")].patterns}
    assert "connecticut" not in {x.lower for x in by[iri("Connecticut River Valley")].patterns}
    assert iri("Humidor") not in by
    assert by[iri("Robusto")].threshold == 0.8
    assert compile_profile(b, ov).profile_hash == p.profile_hash


def test_fr_ont_05_unknown_concept_in_overrides_is_rejected() -> None:
    with pytest.raises(ValidationError) as err:
        compile_profile(_bundle(), Overrides(excluded_classes=["Nonexistent"]))
    assert err.value.details["unknown"] == ["Nonexistent"]


def test_invalid_rdf_is_a_validation_error() -> None:
    bad = OntologyBundle(
        source_name="t",
        kind="file",
        locator="x",
        release=None,
        ontology_bytes=b"@prefix : <x> . :a :b",
        ontology_format="turtle",
    )
    with pytest.raises(ValidationError):
        compile_profile(bad)


def test_fr_ont_04_one_letter_labels_are_reported_not_matched() -> None:
    p = compile_profile(_bundle(FULL, FULL_SHAPES))
    a_size = next(c for c in p.body.concepts if c.iri == iri("A Size"))
    assert a_size.unmatchable_labels == ["A"]
    assert "a" not in {x.lower for x in a_size.patterns}
    assert p.quality.unmatchable_labels == {iri("A Size"): ["A"]}


def test_fr_ont_05_class_thresholds_are_inherited_and_filter_mentions() -> None:
    from textloom.documents import ParsedDocument
    from textloom.pipeline.runtime import Context, class_thresholds

    ov = Overrides(thresholds={"Vitolas": 0.95, "Robusto": 0.8})
    p = compile_profile(_bundle(), ov)
    eff = class_thresholds(p)
    assert eff[iri("Robusto")] == 0.8  # its own override wins
    assert eff[iri("Corona")] == 0.95  # inherited from Vitolas
    assert iri("Wrapper") not in eff
    doc = ParsedDocument(
        uri="file:///x.txt",
        sha256="0" * 64,
        media_type="text/plain",
        parser="text",
        text="x",
        units=[],
        pages=1,
        language="en",
    )
    ctx = Context(doc=doc, profile=p, thresholds={"mention": 0.5}, entity_namespace="urn:x/")
    assert not ctx.keeps(iri("Corona"), 0.9)
    assert ctx.keeps(iri("Robusto"), 0.9)
    assert ctx.keeps(iri("Wrapper"), 0.1)  # no override: the stage's global threshold applies
    assert ctx.class_threshold(iri("Wrapper")) == 0.5
