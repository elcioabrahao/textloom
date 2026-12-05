"""FR-EVAL-03 / v1 criterion: where a system loses, by relation type (M3 item 1)."""

from __future__ import annotations

from textloom.evaluation.analysis import analyse, analysis_markdown
from textloom.evaluation.text2kgbench import Item, Ontology, Sentence

ONTO = Ontology(
    dataset="dbpedia_webnlg",
    id="ont_1_film",
    title="Film",
    concepts=[{"qid": "Film", "label": "Film"}, {"qid": "Person", "label": "Person"}],
    relations=[
        {"pid": "director", "label": "director", "domain": "Film", "range": "Person"},
        {"pid": "writer", "label": "writer", "domain": "Film", "range": "Person"},
        {"pid": "runtime", "label": "runtime", "domain": "Film", "range": "number"},
        {"pid": "releaseDate", "label": "release date", "domain": "Film", "range": "Date"},
    ],
)
S1 = Sentence(
    id="s1",
    text="Up was directed by Pete Docter and runs 96 minutes.",
    triples=[("Up", "director", "Pete Docter"), ("Up", "runtime", "96.0")],
)
S2 = Sentence(
    id="s2",
    text="Bob Peterson wrote Up, released on 29 May 2009.",
    triples=[("Up", "writer", "Bob Peterson"), ("Up", "release date", "2009-05-29")],
)
ITEMS = [Item(ontology=ONTO, sentences=[S1, S2], examples=[])]


def test_fr_eval_03_per_relation_counts_follow_the_metric() -> None:
    preds = {
        "s1": [("Up", "director", "Pete Docter"), ("Up", "writer", "Pete Docter")],
        "s2": [],
    }
    a = analyse(ITEMS, preds)
    rel = {r.relation: r for r in a.relations}
    assert (rel["director"].gold, rel["director"].predicted, rel["director"].correct) == (1, 1, 1)
    assert rel["director"].f1 == 1.0
    # "writer" is not a gold relation of s1: the metric ignores it, so do we (but count it).
    assert rel["writer"].predicted == 0
    assert rel["writer"].unscored == 1
    assert rel["runtime"].kind == "datatype"
    assert rel["director"].kind == "object"
    assert rel["release date"].kind == "datatype"


def test_fr_eval_03_misses_are_classified() -> None:
    preds = {
        "s1": [
            ("Pete Docter", "director", "Up"),  # inverted
            ("Up", "runtime", "96.0 minutes"),  # wrong object, boundary
        ],
        "s2": [
            ("Up", "director", "Bob Peterson"),  # wrong relation: writer -> director
            ("Up", "release date", "29 May 2009"),  # wrong object, value form
        ],
    }
    a = analyse(ITEMS, preds)
    assert a.misses == {
        "inverted": 1,
        "object_boundary": 1,
        "wrong_relation": 1,
        "object_value": 1,
    }
    assert a.confusion == {("writer", "director"): 1}
    by_rel = {r.relation: r for r in a.relations}
    assert by_rel["writer"].misses == {"wrong_relation": 1}


def test_fr_eval_03_missed_entirely_and_subject_errors() -> None:
    preds = {"s1": [("Docter film Up", "director", "Pete Docter")], "s2": []}
    a = analyse(ITEMS, preds)
    assert a.misses["subject_boundary"] == 1
    assert a.misses["missed"] == 3


def test_fr_eval_03_kind_totals_and_samples_are_deterministic() -> None:
    preds = {"s1": [("Up", "director", "Pete Docter")], "s2": []}
    a = analyse(ITEMS, preds)
    assert a.by_kind["object"].correct == 1
    assert a.by_kind["object"].gold == 2
    assert a.by_kind["datatype"].gold == 2
    assert a.samples == analyse(ITEMS, preds).samples
    assert a.samples["writer"][0]["sentence"] == "s2"


def test_fr_eval_03_report_ranks_relations_by_triples_lost() -> None:
    hybrid = analyse(ITEMS, {"s1": [], "s2": [("Up", "writer", "Bob Peterson")]})
    llm = analyse(
        ITEMS,
        {
            "s1": [("Up", "director", "Pete Docter"), ("Up", "runtime", "96.0")],
            "s2": [("Up", "writer", "Bob Peterson")],
        },
    )
    md = analysis_markdown({"hybrid": hybrid, "llm-only": llm}, focus="hybrid")
    assert "Sample errors" not in md  # benchmark text stays out unless asked (ADR 0012)
    with_samples = analysis_markdown({"hybrid": hybrid, "llm-only": llm}, samples=True)
    assert "Up was directed by Pete Docter" in with_samples
    lost = md.split("## Where `hybrid` loses", 1)[1]
    # director and runtime are lost (1 each); writer is not; ties break by name.
    assert lost.index("| director |") < lost.index("| runtime |")
    assert "| writer |" not in lost.split("## ", 1)[0]
    assert "| object |" in md
    assert "| datatype |" in md
