"""FR-EXT-04 with the opt-in soft domain/range mode (ADR 0022)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import iri
from tests.unit.test_pipeline_precise import _profile_and_shapes  # pyright: ignore[reportPrivateUsage]
from textloom.config import LicencePolicy
from textloom.pipeline.model import Mention, Sentence, ValueMention
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate
from textloom.stages.parse_text import parse_text
from textloom.stages.relations import RelationsStage
from textloom.stages.validation import ValidationStage

TEXT = "The humidor keeps cigars for 18 months."


def out_of_domain_context() -> Context:
    profile, _shapes = _profile_and_shapes()
    data = TEXT.encode()
    doc = parse_text(
        data, uri="file:///t.txt", sha256=hashlib.sha256(data).hexdigest(), media_type="text/plain"
    )
    humidor = Mention(
        id="m1",
        start=4,
        end=11,
        text="humidor",
        sentence=0,
        page=None,
        extractor="lexical",
        score=1.0,
        iri=iri("Humidor"),
    )
    months = ValueMention(
        start=29,
        end=38,
        text="18 months",
        sentence=0,
        value=18,
        datatype=None,
        unit=None,
        kind="number",
    )
    ctx = Context(doc=doc, profile=profile, thresholds={}, entity_namespace="urn:t:")
    ctx.sentences = [Sentence(index=0, unit=0, start=0, end=len(TEXT), page=None)]
    ctx.mentions, ctx.values = [humidor], [months]
    # Aging.months has domain Aging: a humidor is outside it.
    ctx.relations = [
        RelationCandidate(
            subject=humidor,
            predicate=iri("Aging.months"),
            object=months,
            score=0.9,
            extractor="relex",
            sentence=0,
        )
    ]
    return ctx


def run_validation(mode: str | None) -> Any:
    ctx = out_of_domain_context()
    options = {} if mode is None else {"domain_range": mode}
    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    ValidationStage(loader, options).run(ctx)
    return next(f for f in ctx.facts if f.predicate == iri("Aging.months"))


def test_fr_ext_04_strict_by_default_rejects_out_of_domain() -> None:
    fact = run_validation(None)
    assert fact.status == "rejected"
    assert fact.violated_rule == f"domain:{iri('Aging.months')}"
    assert run_validation("strict").status == "rejected"


def test_adr_0022_soft_mode_keeps_out_of_domain_for_review() -> None:
    fact = run_validation("soft")
    assert fact.status == "needs_review"  # never "valid"
    assert fact.violated_rule == f"domain:{iri('Aging.months')}"


def test_adr_0022_unknown_mode_is_refused() -> None:
    from textloom.errors import ValidationError

    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    with pytest.raises(ValidationError):
        ValidationStage(loader, {"domain_range": "loose"})
    with pytest.raises(ValidationError):
        RelationsStage(loader, {"domain_range": "loose"})


def test_adr_0022_soft_mode_relaxes_only_model_relations() -> None:
    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    strict = RelationsStage(loader, {})
    soft = RelationsStage(loader, {"domain_range": "soft"})
    person, org = {"Person"}, ["Organisation"]
    assert not strict.allows(person, org, extractor="relex")
    assert soft.allows(person, org, extractor="relex")
    assert not soft.allows(person, org, extractor="rules")  # rules pick direction with types
    assert soft.allows(person, [], extractor="rules")  # no declared constraint


def test_fr_ext_05_bad_literal_stays_rejected_in_soft_mode() -> None:
    ctx = out_of_domain_context()
    ctx.values[0] = ctx.values[0].model_copy(update={"value": "eighteen"})
    rc = ctx.relations[0]
    ctx.relations = [
        RelationCandidate(
            subject=rc.subject,
            predicate=rc.predicate,
            object=ctx.values[0],
            score=rc.score,
            extractor=rc.extractor,
            sentence=rc.sentence,
        )
    ]
    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    ValidationStage(loader, {"domain_range": "soft"}).run(ctx)
    fact = next(f for f in ctx.facts if f.predicate == iri("Aging.months"))
    assert fact.status == "rejected"
    assert fact.violated_rule == f"datatype:{iri('Aging.months')}"


def test_fr_ext_04_relex_class_labels_prefer_domain_and_range_classes() -> None:
    from textloom.stages.relations import relex_class_labels

    labels = {f"A{i:02d}": [f"urn:c:A{i:02d}"] for i in range(30)}
    labels["Zebra"] = ["urn:c:Zebra"]  # alphabetically last, but a range
    chosen = relex_class_labels(labels, {"urn:c:Zebra", "urn:c:A29"}, limit=25)
    assert len(chosen) == 25
    assert "Zebra" in chosen
    assert "A29" in chosen
    assert chosen == sorted(chosen)  # deterministic order for the model prompt
