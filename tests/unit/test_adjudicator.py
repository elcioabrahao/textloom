"""FR-EXT-08 adjudicator: typed options for pairs without candidates (ADR 0024), NFR-SEC-05."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from textloom.config import LicencePolicy
from textloom.evaluation.harness import profile_for
from textloom.evaluation.text2kgbench import Ontology, base_iri, prop_iri
from textloom.pipeline.model import Mention, Sentence, ValueMention
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate
from textloom.stages.adjudicator import AdjudicatorStage
from textloom.stages.parse_text import parse_text

ONTO = Ontology(
    dataset="dbpedia_webnlg",
    id="ont_t_film",
    title="Film",
    concepts=[
        {"qid": "Film", "label": "Film"},
        {"qid": "Person", "label": "Person"},
        {"qid": "Company", "label": "Company"},
    ],
    relations=[
        {"pid": "director", "label": "director", "domain": "Film", "range": "Person"},
        {"pid": "writer", "label": "writer", "domain": "Film", "range": "Person"},
        {"pid": "distributor", "label": "distributor", "domain": "Film", "range": "Company"},
        {"pid": "runtime", "label": "runtime", "domain": "Film", "range": "number"},
        {"pid": "releaseDate", "label": "release date", "domain": "Film", "range": "Date"},
    ],
)
TEXT = "Super Capers, made by Ray Griggs, runs 98 minutes."
CLS = base_iri(ONTO.id) + "class/"


class FakeProvider:
    model = "fake"

    def __init__(self, answer: str | None) -> None:
        self.answer = answer
        self.calls: list[dict[str, Any]] = []
        from textloom.llm import Usage

        self.usage = Usage()

    def choose(self, passage: str, question: str, options: list[str]) -> int:
        self.calls.append({"passage": passage, "question": question, "options": options})
        self.usage.add("fake", 10, 1)
        for i, o in enumerate(options):
            if self.answer and o.startswith(self.answer):
                return i
        return -1


def mention(text: str, cls: str) -> Mention:
    start = TEXT.index(text)
    return Mention(
        id=f"m{start}",
        start=start,
        end=start + len(text),
        text=text,
        sentence=0,
        page=None,
        extractor="gliner",
        score=0.9,
        entity_class=CLS + cls,
    )


def context(relations: list[RelationCandidate] | None = None) -> Context:
    data = TEXT.encode()
    doc = parse_text(
        data, uri="file:///t.txt", sha256=hashlib.sha256(data).hexdigest(), media_type="text/plain"
    )
    ctx = Context(
        doc=doc,
        profile=profile_for(ONTO),
        thresholds={"adjudicate_below": 0.7, "review_below": 0.7},
        entity_namespace="urn:t:",
    )
    ctx.sentences = [Sentence(index=0, unit=0, start=0, end=len(TEXT), page=None)]
    film, person = mention("Super Capers", "Film"), mention("Ray Griggs", "Person")
    start = TEXT.index("98 minutes")
    value = ValueMention(
        start=start,
        end=start + 10,
        text="98 minutes",
        sentence=0,
        value=98.0,
        datatype=None,
        unit="minute",
        kind="number",
    )
    ctx.mentions, ctx.values = [film, person], [value]
    ctx.relations = relations or []
    return ctx


def run(ctx: Context, provider: FakeProvider, **options: Any) -> list[RelationCandidate]:
    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    AdjudicatorStage(loader, {"provider": provider, **options}).run(ctx)
    return ctx.relations


def test_fr_ext_08_default_mode_never_asks_about_pairs_without_candidates() -> None:
    provider = FakeProvider("director")
    assert run(context(), provider) == []
    assert provider.calls == []


def test_adr_0024_typed_mode_offers_the_properties_the_types_allow() -> None:
    provider = FakeProvider("director")
    out = run(context(), provider, adjudicate_pairs="typed")
    [film_person] = [c for c in provider.calls if any("director" in o for o in c["options"])]
    # Only properties whose domain and range fit Film -> Person, never distributor.
    assert sorted(o.split(" (")[0] for o in film_person["options"]) == ["director", "writer"]
    [rc] = [r for r in out if r.predicate == prop_iri(ONTO.id, "director")]
    assert (rc.subject.text, getattr(rc.object, "text", "")) == ("Super Capers", "Ray Griggs")
    assert rc.extractor == "llm"
    assert rc.score < 0.7  # found by the model alone: its fact goes to review


def test_adr_0024_typed_mode_offers_datatype_properties_for_values() -> None:
    provider = FakeProvider("runtime")
    out = run(context(), provider, adjudicate_pairs="typed")
    value_call = next(c for c in provider.calls if any("runtime" in o for o in c["options"]))
    assert all("release date" not in o for o in value_call["options"])  # a number is no date
    assert any(r.predicate == prop_iri(ONTO.id, "runtime") for r in out)


def test_nfr_sec_05_document_text_only_in_the_passage() -> None:
    provider = FakeProvider(None)
    run(context(), provider, adjudicate_pairs="typed")
    assert provider.calls
    for call in provider.calls:
        assert "[[A]]" in call["passage"]
        assert "[[B]]" in call["passage"]
        for doc_text in ("Super Capers", "Ray Griggs", "98 minutes"):
            assert doc_text not in call["question"]
            assert all(doc_text not in o for o in call["options"])


def test_adr_0024_pairs_per_sentence_are_capped() -> None:
    provider = FakeProvider(None)
    run(context(), provider, adjudicate_pairs="typed", adjudicate_max_pairs=1)
    assert len(provider.calls) == 1


def test_fr_ext_08_low_candidates_are_still_adjudicated_among_their_own_options() -> None:
    ctx = context()
    film, person = ctx.mentions
    low = RelationCandidate(
        subject=film,
        predicate=prop_iri(ONTO.id, "writer"),
        object=person,
        score=0.5,
        extractor="relex",
        sentence=0,
    )
    ctx.relations = [low]
    provider = FakeProvider("writer")
    out = run(ctx, provider)
    assert [o.split(" (")[0] for o in provider.calls[0]["options"]] == ["writer"]
    assert [(r.predicate, r.extractor) for r in out] == [(prop_iri(ONTO.id, "writer"), "llm")]
