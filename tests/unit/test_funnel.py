"""M3 item 2: where in the pipeline each gold triple is lost (FR-EVAL-03 diagnostics)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from textloom.evaluation.funnel import STAGES, funnel

PREFIX = "https://textloom.invalid/text2kgbench/o/prop/"


def mention(text: str) -> Any:
    return SimpleNamespace(text=text)


def value(text: str, v: Any) -> Any:
    return SimpleNamespace(text=text, value=v)


def cand(s: Any, p: str, o: Any) -> Any:
    return SimpleNamespace(subject=s, predicate=PREFIX + p, object=o)


def fact(s: str, p: str, o: str, status: str = "valid") -> Any:
    return SimpleNamespace(
        subject_label=s, predicate=PREFIX + p, object_label=o, status=status, kind="relation"
    )


UP, DOCTER, BOB = mention("Up"), mention("Pete Docter"), mention("Bob Peterson")
RUNTIME = value("96 minutes", 96.0)


def ctx(**kw: Any) -> Any:
    base: dict[str, Any] = {"mentions": [], "values": [], "relations": [], "facts": []}
    base.update(kw)
    return SimpleNamespace(**base)


def test_funnel_stage_order_is_the_pipeline_order() -> None:
    assert STAGES == (
        "subject_not_found",
        "object_not_found",
        "no_candidate_for_pair",
        "candidate_other_relation",
        "dropped_after_candidate",
        "span_or_value_mismatch",
        "correct",
    )


def test_funnel_finds_the_first_stage_that_lost_each_triple() -> None:
    gold = [
        ("Up", "director", "Pete Docter"),  # correct
        ("Up", "writer", "Bob Peterson"),  # pair seen, only as director
        ("Up", "runtime", "96.0"),  # value found, no candidate
        ("Toy_Story", "director", "Pete Docter"),  # subject never mentioned
        ("Up", "composer", "Michael Giacchino"),  # object never mentioned
        ("Up", "producer", "Pete Docter"),  # candidate made, fact rejected
    ]
    c = ctx(
        mentions=[UP, DOCTER, BOB],
        values=[RUNTIME],
        relations=[
            cand(UP, "director", DOCTER),
            cand(UP, "director", BOB),
            cand(UP, "producer", DOCTER),
        ],
        facts=[
            fact("Up", "director", "Pete Docter"),
            fact("Up", "director", "Bob Peterson"),
            fact("Up", "producer", "Pete Docter", status="rejected"),
        ],
    )
    assert funnel(c, gold, PREFIX) == [
        "correct",
        "candidate_other_relation",
        "no_candidate_for_pair",
        "subject_not_found",
        "object_not_found",
        "dropped_after_candidate",
    ]


def test_funnel_matches_spans_loosely_but_relations_exactly() -> None:
    # "(19255) 1994 VK8" vs the mention "1994 VK8": the entity was found (boundary aside).
    vk8 = mention("1994 VK8")
    c = ctx(mentions=[vk8], values=[value("8788850000.0", 8788850000.0)])
    assert funnel(c, [("(19255)_1994_VK8", "orbitalPeriod", "8788850000.0")], PREFIX) == [
        "no_candidate_for_pair"
    ]
    # Relation labels with spaces map to IRIs with underscores.
    c2 = ctx(
        mentions=[UP, DOCTER],
        relations=[cand(UP, "release_date", DOCTER)],
        facts=[fact("Up", "release_date", "Pete Docter")],
    )
    assert funnel(c2, [("Up", "release date", "Pete Docter")], PREFIX) == ["correct"]


def test_funnel_separates_span_mismatch_from_correct() -> None:
    c = ctx(
        mentions=[UP, RUNTIME],
        values=[RUNTIME],
        relations=[cand(UP, "runtime", RUNTIME)],
        facts=[fact("Up", "runtime", "96 minutes")],
    )
    # The fact exists, but "96 minutes" is not the gold's "96.0" for the metric.
    assert funnel(c, [("Up", "runtime", "96.0")], PREFIX) == ["span_or_value_mismatch"]
    assert funnel(c, [("Up", "runtime", "96.0")], PREFIX, [("Up", "runtime", "96.0")]) == [
        "correct"
    ]
