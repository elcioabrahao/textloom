"""A class word preceded by proper nouns names an entity of that class (ADR 0023)."""

from __future__ import annotations

from textloom.stages.references import proper_name_span


def test_proper_nouns_before_a_class_word_form_its_name() -> None:
    tokens = [
        ("Abilene", "PROPN", 0),
        ("Regional", "PROPN", 8),
        ("Airport", "PROPN", 17),
        ("serves", "VERB", 25),
    ]
    assert proper_name_span(tokens, 17, 24) == (0, 24)


def test_no_proper_nouns_no_name() -> None:
    tokens = [("The", "DET", 0), ("airport", "NOUN", 4), ("serves", "VERB", 12)]
    assert proper_name_span(tokens, 4, 11) is None


def test_name_stops_at_a_non_proper_token() -> None:
    tokens = [
        ("near", "ADP", 0),
        ("La", "PROPN", 5),
        ("Plata", "PROPN", 8),
        ("Astronomical", "PROPN", 14),
        ("Observatory", "PROPN", 27),
    ]
    assert proper_name_span(tokens, 27, 38) == (5, 38)
