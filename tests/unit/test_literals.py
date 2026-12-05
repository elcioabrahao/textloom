"""FR-EXT-05 / FR-OUT-01: literals are written in their datatype's lexical form."""

from __future__ import annotations

import datetime as dt

from textloom.stages.validation import (  # pyright: ignore[reportPrivateUsage]
    _literal_ok,
    _literal_text,
)

XSD = "http://www.w3.org/2001/XMLSchema#"


def test_fr_ext_05_years_are_written_without_a_decimal_point() -> None:
    assert _literal_text(1988.0, XSD + "gYear") == "1988"
    assert _literal_text(dt.date(1907, 7, 11), XSD + "gYear") == "1907"
    assert _literal_text("1956", XSD + "gYear") == "1956"
    assert _literal_text(300.0, XSD + "integer") == "300"
    assert _literal_text(dt.date(1923, 11, 18), XSD + "date") == "1923-11-18"


def test_fr_ext_05_a_bare_number_is_not_a_date() -> None:
    assert not _literal_ok(18.0, XSD + "date")  # "born on the 18th" is not a date
    assert _literal_ok(dt.date(1923, 11, 18), XSD + "date")
    assert _literal_ok("1923-11-18", XSD + "date")
    assert _literal_ok(1988.0, XSD + "gYear")
    assert not _literal_ok(18.5, XSD + "gYear")
    assert _literal_ok(546.0, XSD + "decimal")
    assert _literal_ok("anything", XSD + "string")


def test_fr_ext_05_a_year_for_a_date_property_becomes_a_gyear() -> None:
    from textloom.stages.validation import _literal_datatype  # pyright: ignore[reportPrivateUsage]

    assert _literal_datatype(2001.0, XSD + "date") == XSD + "gYear"
    assert _literal_datatype("2001", XSD + "date") == XSD + "gYear"  # relex values are text
    assert _literal_datatype(18.0, XSD + "date") == XSD + "date"  # still not a date: rejected
    assert _literal_datatype("1923-11-18", XSD + "date") == XSD + "date"
    assert _literal_datatype(2001.0, XSD + "decimal") == XSD + "decimal"
