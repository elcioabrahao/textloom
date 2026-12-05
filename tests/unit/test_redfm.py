"""Multilingual benchmark adapter (FR-EVAL-01, FR-EXT-11; ADR 0028). Synthetic passages only."""

from __future__ import annotations

import json
from pathlib import Path

from textloom.evaluation import redfm
from textloom.evaluation.redfm import Arg, GoldTriple, Passage


def _passage(text: str, triples: list[GoldTriple]) -> Passage:
    return Passage("x:1", "de", text, triples)


def test_fr_eval_01_redfm_argument_matching_is_language_agnostic() -> None:
    text = "Die Nikon D1 ist eine Kamera des japanischen Herstellers Nikon."
    gold = Arg("Nikon D1", 4, 12, "MISC")
    assert redfm.arg_matches("Nikon D1", gold, text)
    assert redfm.arg_matches("nikon d1", gold, text)
    assert redfm.arg_matches("Die Nikon D1", gold, text)  # contains, shorter >= half
    assert not redfm.arg_matches("Die Nikon D1 ist eine Kamera", gold, text)
    assert not redfm.arg_matches("D", gold, text)
    zh = Arg("东京", 0, 2, "LOC")
    assert redfm.arg_matches("东京", zh, "东京是日本的首都。")
    date = Arg("im Oktober 1999", 0, 15, "DATE", "1999-10-01T00:00:00Z")
    assert redfm.arg_matches("1999-10-01", date, "")
    assert not redfm.arg_matches("2000", date, "")


def test_fr_eval_01_redfm_scores_each_gold_triple_once_and_ignores_other_relations() -> None:
    text = "Nikon D1 wird von Nikon hergestellt."
    g = GoldTriple(Arg("Nikon D1", 0, 8, "MISC"), "P176", Arg("Nikon", 18, 23, "ORG"))
    p = _passage(text, [g])
    s = redfm.score_passage(
        p,
        [("Nikon D1", "P176", "Nikon"), ("Nikon D1", "P176", "Nikon"), ("Nikon", "P17", "x")],
        {"P176", "P17"},
    )
    assert (s.p, s.r, s.f1) == (1.0, 1.0, 1.0)
    assert s.oc == 1.0
    wrong = redfm.score_passage(p, [("Nikon D1", "P176", "Canon")], {"P176"})
    assert (wrong.p, wrong.r) == (0.0, 0.0)
    assert wrong.oh == 1.0  # "Canon" is not in the passage
    none = redfm.score_passage(p, [], {"P176"})
    assert (none.f1, none.oc) == (0.0, 1.0)


def test_fr_ont_06_redfm_label_modes_keep_english_and_the_passage_language() -> None:
    en = redfm.ontology_bytes("en", "de").decode()
    native = redfm.ontology_bytes("native", "de").decode()
    every = redfm.ontology_bytes("all", "de").decode()
    assert '"Geburtsort"@de' not in en
    assert '"place of birth"@en' in en
    assert '"Geburtsort"@de' in native
    assert "@uk" not in native
    assert "@uk" in every
    assert "@zh" in every


def test_fr_eval_01_redfm_benchmark_ontology_has_the_32_relations_in_ten_languages() -> None:
    assert len(redfm.ontology_pids()) == 32
    labels = redfm.relation_labels()
    assert labels["P19"] == "place of birth"
    assert len(labels) == 32
    ttl = redfm.ONTOLOGY.read_text(encoding="utf-8")
    for lang in redfm.LANGUAGES:
        assert f"@{lang}" in ttl


def test_fr_eval_01_redfm_loader_keeps_benchmark_relations_and_subsets(tmp_path: Path) -> None:
    def row(i: int, pid: str) -> str:
        ent = {"uri": "Q1", "boundaries": [0, 1], "surfaceform": "A", "type": "PER"}
        rel = {"subject": ent, "predicate": {"uri": pid, "surfaceform": "x"}, "object": ent}
        return json.dumps({"docid": str(i), "text": "A", "relations": [rel], "entities": []})

    lines = [row(i, "P19" if i % 2 else "P9999") for i in range(200)]
    (tmp_path / "test.ru.jsonl").write_text("\n".join(lines), encoding="utf-8")
    pids = redfm.ontology_pids()
    full = redfm.load_language(tmp_path, "ru", "full", pids)
    assert len(full) == 100
    assert all(t.pid == "P19" for p in full for t in p.triples)
    assert len(redfm.load_language(tmp_path, "ru", "ci", pids)) == redfm.CI_PER_LANGUAGE
