"""FR-EXT-05: numbers, units and dates."""

from __future__ import annotations

import pytest

from textloom.pipeline.model import ValueMention
from textloom.stages.values import canonical_unit, convert, find_values, parse_number


@pytest.mark.parametrize(
    ("text", "value"),
    [("18", 18.0), ("5.625", 5.625), ("1,234", 1234.0), ("5 5/8", 5.625), ("3/4", 0.75)],
)
def test_fr_ext_05_parse_number(text: str, value: float) -> None:
    assert parse_number(text) == value


def test_fr_ext_05_find_values_with_units_and_dates() -> None:
    vals = find_values(
        "A 5 5/8 inches cigar, ring gauge 42, made on 12 March 2020 and aged 18 months.", 100, 3
    )
    got = [(v.kind, v.value, v.unit) for v in vals]
    assert ("number", 5.625, "inches") in got
    assert ("number", 42.0, None) in got
    assert ("date", "2020-03-12", None) in got
    assert ("number", 18.0, "months") in got
    assert all(v.start >= 100 for v in vals)


def _v(value: float, unit: str | None) -> ValueMention:
    return ValueMention(
        start=0, end=1, text="x", sentence=0, value=value, datatype=None, unit=unit, kind="number"
    )


def test_fr_ext_05_unit_conversion() -> None:
    assert convert(_v(127, "mm"), "inch") == pytest.approx(5.0)
    assert convert(_v(2, "years"), "month") == 24.0
    assert convert(_v(5, "inches"), "month") is None
    assert canonical_unit("1/64 inch") == "ring_gauge"
