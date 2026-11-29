"""M0 preview matcher (ADR 0007): label matching with exact case for short labels."""

from __future__ import annotations

import asyncio
from typing import Any

from tests.conftest import DOCS, FULL, FULL_SHAPES, SLICE, SLICE_SHAPES, iri
from textloom.core.preview import Matcher
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import FileLoader
from textloom.stages.parse_text import parse_text


def _matcher(path=SLICE, shapes=SLICE_SHAPES) -> Matcher:
    bundle = asyncio.run(FileLoader("t", str(path), shapes_uri=str(shapes)).load())
    return Matcher.from_profile(compile_profile(bundle))


def _doc(text: str):
    return parse_text(text.encode(), uri="p", sha256="0", media_type="text/plain")


def test_preview_finds_every_gold_mention_in_txt(gold: dict[str, Any]) -> None:
    m = _matcher()
    for name, expected in gold["documents"].items():
        found = {
            (x["start"], tuple(x["concepts"]))
            for x in m.find(
                parse_text(
                    (DOCS / f"{name}.txt").read_bytes(),
                    uri=name,
                    sha256="0",
                    media_type="text/plain",
                )
            )
        }
        want = {(g["start"], (iri(g["concept"]),)) for g in expected["mentions"]}
        assert want == found, name


def test_short_labels_match_exact_case_only() -> None:
    m = _matcher(FULL, FULL_SHAPES)
    hits = m.find(_doc("A Robusto is a good cigar. Toro and toro."))
    concepts = {(h["surface"], tuple(h["concepts"])) for h in hits}
    assert not any(iri("A Size") in c for _, c in concepts)
    assert ("Toro", (iri("Toro"),)) in concepts
    assert not any(s == "toro" for s, _ in concepts)
