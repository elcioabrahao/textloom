"""Light reference resolution for relation arguments (FR-EXT-06; ADR 0023)."""

from __future__ import annotations

from textloom.pipeline.model import Mention, ValueMention
from textloom.pipeline.runtime import RelationCandidate
from textloom.stages.references import resolve_references

C = "urn:c:"
PRONOUNS = frozenset({"it", "he", "she", "they"})
ARTICLES = ("the", "a", "an")
CLASS_WORDS = {"college": C + "University", "airport": C + "Airport"}
ANCESTORS: dict[str, list[str]] = {}


def m(
    text: str, start: int, sentence: int = 0, cls: str | None = None, iri: str | None = None
) -> Mention:
    return Mention(
        id=f"m{start}",
        start=start,
        end=start + len(text),
        text=text,
        sentence=sentence,
        page=None,
        extractor="gliner",
        score=0.9,
        entity_class=cls,
        iri=iri,
    )


def rel(
    subject: Mention, obj: Mention | ValueMention, predicate: str = "urn:p:x"
) -> RelationCandidate:
    return RelationCandidate(
        subject=subject, predicate=predicate, object=obj, score=0.8, extractor="relex", sentence=0
    )


def run(
    mentions: list[Mention],
    relations: list[RelationCandidate],
    domains: dict[str, list[str]] | None = None,
) -> list[tuple[str, str]]:
    out = resolve_references(
        mentions,
        relations,
        class_words=CLASS_WORDS,
        pronouns=PRONOUNS,
        articles=ARTICLES,
        ancestors=ANCESTORS,
        domains=domains or {},
    )
    return [(r.subject.text, getattr(r.object, "text", "")) for r in out]


def test_contained_span_takes_the_longest_name() -> None:
    full = m("AWH Engineering College", 0, cls=C + "University")
    short = m("College", 16, cls=C + "University")
    city = m("Kerala", 40, cls=C + "Place")
    assert run([full, short, city], [rel(short, city)]) == [("AWH Engineering College", "Kerala")]


def test_class_word_takes_the_nearest_named_mention_of_its_class() -> None:
    airport = m("Abilene Regional Airport", 0, sentence=0, cls=C + "Airport")
    word = m("The airport", 40, sentence=1, iri=C + "Airport")  # a concept mention
    height = m("546", 70, sentence=1, cls=C + "Number")
    assert run([airport, word, height], [rel(word, height)]) == [
        ("Abilene Regional Airport", "546")
    ]


def test_class_word_without_a_named_mention_nearby_stays_a_concept_fact() -> None:
    word = m("airport", 200, sentence=5, iri=C + "Airport")
    far = m("Abilene Regional Airport", 0, sentence=0, cls=C + "Airport")
    other = m("Texas", 220, sentence=5, cls=C + "Place")
    # More than one sentence away: the concept itself stays the subject.
    assert run([far, word, other], [rel(word, other)]) == [("airport", "Texas")]


def test_pronoun_takes_the_first_name_of_the_nearest_earlier_sentence() -> None:
    film = m("Super Capers", 0, sentence=0, cls=C + "Film")
    director = m("Ray Griggs", 30, sentence=0, cls=C + "Person")
    it = m("It", 50, sentence=1, cls=C + "Film")
    studio = m("Lionsgate", 70, sentence=1, cls=C + "Company")
    assert run([film, director, it, studio], [rel(it, studio)]) == [("Super Capers", "Lionsgate")]


def test_pronoun_prefers_an_antecedent_that_fits_the_domain() -> None:
    club = m("1. FC Magdeburg", 0, sentence=0, cls=C + "Club")
    person = m("Jens Härtel", 20, sentence=0, cls=C + "Person")
    he = m("He", 50, sentence=1, cls=C + "Person")
    other = m("Berliner AK 07", 60, sentence=1, cls=C + "Club")
    got = run(
        [club, person, he, other], [rel(he, other, "urn:p:club")], {"urn:p:club": [C + "Person"]}
    )
    assert got == [("Jens Härtel", "Berliner AK 07")]


def test_a_resolution_never_links_an_entity_to_itself() -> None:
    film = m("Super Capers", 0, sentence=0, cls=C + "Film")
    it = m("It", 20, sentence=1, cls=C + "Film")
    assert run([film, it], [rel(it, film)]) == [("It", "Super Capers")]


def test_values_and_names_are_left_alone() -> None:
    name = m("Acharya Institute of Technology", 0, cls=C + "University")
    v = ValueMention(
        start=40,
        end=43,
        text="500",
        sentence=0,
        value=500.0,
        datatype=None,
        unit=None,
        kind="number",
    )
    assert run([name], [rel(name, v)]) == [("Acharya Institute of Technology", "500")]


def test_a_mention_linked_to_a_class_counts_as_a_class_word() -> None:
    full = m("AWH Engineering College", 36, sentence=0, cls=C + "University")
    # "College" is not a class label, but linking tied it to the class University.
    word = m("College", 88, sentence=1, cls=C + "University", iri=C + "University")
    staff = m("250", 100, sentence=1, cls=C + "Number")
    assert run([full, word, staff], [rel(word, staff)]) == [("AWH Engineering College", "250")]


def test_trim_span_keeps_a_capitalised_article_inside_a_sentence() -> None:
    from textloom.pipeline.model import trim_span

    text = "Directed by Walter Summers The Flame of Love stars Anna May Wong."
    start = text.index("The Flame")
    assert trim_span(text, start, start + len("The Flame of Love")) == (
        start,
        start + len("The Flame of Love"),
    )
    # At the start of a sentence "The" is just the article.
    text2 = "Fine. The AWH Engineering College was established in 2001."
    s2 = text2.index("The AWH")
    assert trim_span(text2, s2, s2 + len("The AWH Engineering College"))[0] == s2 + 4
    assert trim_span("the airport", 0, 11) == (4, 11)  # lower-case article: always dropped
