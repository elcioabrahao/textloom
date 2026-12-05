"""FR-EVAL-04 format-loss test: rendering, attribution and scoring (ADR 0025)."""

from __future__ import annotations

import hashlib
import io
from types import SimpleNamespace
from typing import Any

import pytest

from textloom.documents import ParsedDocument
from textloom.evaluation import format_loss as fl
from textloom.evaluation.text2kgbench import Item, Ontology, Sentence, prop_iri
from textloom.stages.parse_text import parse_text

ONTO = Ontology(
    dataset="dbpedia_webnlg",
    id="ont_t_film",
    title="Film",
    concepts=[{"qid": "Film", "label": "Film"}, {"qid": "Person", "label": "Person"}],
    relations=[{"pid": "director", "label": "director", "domain": "Film", "range": "Person"}],
)
SENTS = [
    Sentence(
        "s1",
        "Super Capers was directed by Ray Griggs.",
        [("Super_Capers", "director", "Ray_Griggs")],
    ),
    Sentence("s2", "Alien was directed by Ridley Scott.", [("Alien", "director", "Ridley_Scott")]),
    Sentence(
        "s3", "Jaws is a film by Steven Spielberg.", [("Jaws", "director", "Steven_Spielberg")]
    ),
    Sentence("s4", "Heat was directed by Michael Mann.", [("Heat", "director", "Michael_Mann")]),
]
ITEM = Item(ontology=ONTO, sentences=SENTS, examples=[])


def test_fr_eval_04_documents_group_sentences_in_paragraphs() -> None:
    src = fl.source_doc(ITEM, per_paragraph=3)
    assert src.title == "Film"
    assert [len(p) for p in src.paragraphs] == [3, 1]
    assert src.paragraph_texts()[1] == "Heat was directed by Michael Mann."


def test_fr_eval_04_txt_rendering_is_title_and_paragraphs() -> None:
    text = fl.render(fl.source_doc(ITEM), "txt").decode()
    assert text.split("\n\n")[0] == "Film"
    assert all(s.text in text for s in SENTS)


@pytest.mark.parametrize("style", fl.STYLES)
def test_fr_eval_04_pdf_layouts_are_deterministic(style: str) -> None:
    src = fl.source_doc(ITEM)
    a, b = fl.render(src, f"pdf-{style}"), fl.render(src, f"pdf-{style}")
    assert a.startswith(b"%PDF")
    assert a == b


@pytest.mark.parametrize("style", fl.STYLES)
def test_fr_eval_04_docx_layouts_hold_every_sentence(style: str) -> None:
    import docx

    data = fl.render(fl.source_doc(ITEM), f"docx-{style}")
    document = docx.Document(io.BytesIO(data))
    texts = [p.text for p in document.paragraphs]
    for table in document.tables:
        texts += [c.text for row in table.rows for c in row.cells]
    body = " ".join(texts)
    assert all(s.text in body for s in SENTS)
    if style == "headers":
        assert fl.HEADER in document.sections[0].header.paragraphs[0].text
    if style == "2col":
        xml = document.sections[0]._sectPr.xml  # pyright: ignore[reportPrivateUsage]
        assert 'w:num="2"' in xml


def test_fr_eval_04_unknown_layout_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown layout"):
        fl.render(fl.source_doc(ITEM), "pdf-3col")


def test_fr_eval_04_attribution_follows_the_passage() -> None:
    passage = "Alien was directed by Ridley Scott."
    assert fl.attribute(passage, "Alien", "Ridley Scott", SENTS) is SENTS[1]


def test_fr_eval_04_attribution_splits_merged_sentences_by_subject_and_object() -> None:
    # A parser joined two sentences: the one that holds the subject and object wins.
    merged = SENTS[0].text + " " + SENTS[1].text
    assert fl.attribute(merged, "Alien", "Ridley Scott", SENTS) is SENTS[1]
    assert fl.attribute(merged, "Super Capers", "Ray Griggs", SENTS) is SENTS[0]


def test_fr_eval_04_header_text_is_attributed_to_nothing() -> None:
    assert fl.attribute("Format-loss test — Film", "Film", "Page 2", SENTS) is None


def test_fr_eval_04_intact_share_ignores_line_breaks_and_case() -> None:
    parsed = "FILM\nSuper Capers was\ndirected by Ray Griggs. Alien was directed by Ridley"
    assert fl.intact_share(SENTS, parsed) == 0.25


def _fact(subject: str, obj: str, sentence: int, evidence: list[Any] | None = None) -> Any:
    return SimpleNamespace(
        status="valid",
        kind="object_property",
        sentence=sentence,
        subject_label=subject,
        object_label=obj,
        predicate=prop_iri(ONTO.id, "director"),
        evidence=evidence or [],
    )


def test_fr_eval_04_scores_drop_when_a_parser_loses_a_sentence() -> None:
    def parse(data: bytes, uri: str, media_type: str) -> ParsedDocument:
        text = fl.render(fl.source_doc(ITEM), "txt").decode()
        if media_type == "application/pdf":
            text = text.replace(SENTS[3].text, "")  # the PDF parser lost the last paragraph
        raw = text.encode()
        return parse_text(
            raw, uri=uri, sha256=hashlib.sha256(raw).hexdigest(), media_type="text/plain"
        )

    def runner(item: Item) -> fl.Runner:
        def run(doc: ParsedDocument) -> tuple[list[Any], dict[int, tuple[int, int]]]:
            facts: list[Any] = []
            spans: dict[int, tuple[int, int]] = {}
            for i, s in enumerate(SENTS):
                start = doc.text.find(s.text)
                if start < 0:
                    continue
                spans[i] = (start, start + len(s.text))
                subj, _rel, obj = s.triples[0]
                facts.append(_fact(subj.replace("_", " "), obj.replace("_", " "), i))
            return facts, spans

        return run

    out = fl.run_format_loss(
        [ITEM],
        ["hybrid"],
        ["txt", "pdf-1col"],
        parse=parse,
        runners={"hybrid": runner},
        surface=lambda f: f.object_label,
    )
    txt, pdf = out["hybrid"]["txt"].summary(), out["hybrid"]["pdf-1col"].summary()
    assert txt["f1"] == 1.0
    assert txt["intact"] == 1.0
    assert pdf["f1"] == 0.75
    assert pdf["intact"] == 0.75
    md = fl.report_markdown(out, "0.0.0", "ci", "abc")
    assert "| hybrid | pdf-1col |" in md
    assert "-0.250" in md


def test_fr_eval_04_a_fact_read_in_two_sentences_counts_for_both() -> None:
    # The document states the same triple twice: one fact, two pieces of evidence.
    a = Sentence(
        "a", "Alien was directed by Ridley Scott.", [("Alien", "director", "Ridley_Scott")]
    )
    b = Sentence("b", "Ridley Scott directed Alien.", [("Alien", "director", "Ridley_Scott")])
    item = Item(ontology=ONTO, sentences=[a, b], examples=[])
    src = fl.source_doc(item, per_paragraph=1)
    raw = fl.render(src, "txt")
    doc = parse_text(raw, uri="u", sha256=hashlib.sha256(raw).hexdigest(), media_type="text/plain")
    spans = {
        i: (doc.text.index(s.text), doc.text.index(s.text) + len(s.text))
        for i, s in enumerate([a, b])
    }
    evidence = [SimpleNamespace(start=lo + 1, exact="x") for lo, _hi in spans.values()]
    fact = _fact("Alien", "Ridley Scott", 0, evidence)
    result = fl.LayoutResult(system="hybrid", layout="txt")
    fl.score_document(item, src, doc, lambda _d: ([fact], spans), lambda f: f.object_label, result)
    assert result.summary()["f1"] == 1.0
