"""Relation choice among same-typed candidates (FR-EXT-04; M3 item 2d)."""

from __future__ import annotations

from textloom.languages import get_pack
from textloom.stages.relations import cue_matches

EN = get_pack("en").derivational_suffixes


def test_cues_match_across_a_word_family() -> None:
    assert cue_matches("composed", {"composer"}, EN)
    assert cue_matches("produced", {"producer"}, EN)
    assert cue_matches("directed", {"director"}, EN)
    assert cue_matches("originated", {"origin"}, EN)
    assert cue_matches("club", {"club"}, EN)
    assert not cue_matches("country", {"count"}, EN)
    assert not cue_matches("compost", {"composer"}, EN)
    assert not cue_matches("produce", {"product"}, EN)


def test_without_pack_suffixes_cues_match_exactly() -> None:
    assert cue_matches("club", {"club"}, ())
    assert not cue_matches("composed", {"composer"}, ())
