"""The full ``balanced`` pipeline with real models (marked ``models``; needs the model cache:
``uv run textloom models download``)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import DOCS, SLICE, SLICE_SHAPES, iri
from tests.unit.test_evaluation import GOLD, ONTO
from textloom.config import LicencePolicy
from textloom.evaluation.harness import run_pipeline_system
from textloom.evaluation.text2kgbench import iter_items
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import FileLoader
from textloom.pipeline.presets import PRESETS
from textloom.pipeline.runtime import ModelLoader, Pipeline
from textloom.stages.parse_text import parse_text

pytestmark = pytest.mark.models
LOADER = ModelLoader(LicencePolicy(), Path.home() / ".cache/textloom/models", offline=True)


def test_fr_ext_02_balanced_keeps_lexical_gold_and_adds_zero_shot(gold: dict[str, Any]) -> None:
    b = asyncio.run(FileLoader("t", str(SLICE), shapes_uri=str(SLICE_SHAPES)).load())
    profile = compile_profile(b)
    p = PRESETS["balanced"]
    pipe = Pipeline.build(p.stages, p.thresholds, LOADER, p.options)
    for name, expected in gold["documents"].items():
        data = (DOCS / f"{name}.txt").read_bytes()
        doc = parse_text(
            data, uri=name, sha256=hashlib.sha256(data).hexdigest(), media_type="text/plain"
        )
        ctx = pipe.run(doc, profile, "urn:e/", b.shapes_bytes.decode() if b.shapes_bytes else None)
        found = {(m.start, m.iri) for m in ctx.mentions}
        for g in expected["mentions"]:
            assert (g["start"], iri(g["concept"])) in found, (name, g)
        assert all(f.evidence for f in ctx.facts)
    assert set(LOADER.loaded()) >= {"gliner-multi", "spacy-en-sm"}


def test_fr_ext_04_hybrid_finds_typed_relations(tmp_path: Path) -> None:
    data = tmp_path / "data" / "dbpedia_webnlg"
    (data / "ontologies").mkdir(parents=True)
    (data / "ground_truth").mkdir(parents=True)
    (tmp_path / "data" / "wikidata_tekgen" / "ontologies").mkdir(parents=True)
    (data / "ontologies/1_university_ontology.json").write_text(json.dumps(ONTO))
    (data / "ground_truth/ont_1_university_ground_truth.jsonl").write_text(
        "\n".join(json.dumps(g) for g in GOLD)
    )
    res = run_pipeline_system("hybrid", list(iter_items(tmp_path, "full")), LOADER)
    triples = res.predictions["ont_1_university_test_1"]
    assert any(r == "country" and o == "Kenya" for _s, r, o in triples)
    assert res.summary()["oc"] == 1.0
