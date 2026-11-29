"""FR-DOC-05: TXT/MD parsing keeps pages, sections and offsets."""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from tests.conftest import DOCS
from textloom.stages.parse_text import parse_text


def _parse(text: str, media_type: str = "text/plain"):
    return parse_text(text.encode("utf-8"), uri="mem:", sha256="0", media_type=media_type)


def test_fr_doc_05_txt_fixtures_have_pages_and_offsets(gold: dict[str, Any]) -> None:
    for name, expected in gold["documents"].items():
        doc = parse_text(
            (DOCS / f"{name}.txt").read_bytes(), uri=name, sha256="0", media_type="text/plain"
        )
        assert doc.pages == expected["pages"]
        assert doc.language == "en"
        for unit in doc.units:
            assert doc.text[unit.start : unit.end] == unit.text
            assert unit.page is not None
        for m in expected["mentions"]:
            assert doc.text[m["start"] : m["start"] + len(m["surface"])] == m["surface"]
            unit = next(u for u in doc.units if u.start <= m["start"] < u.end)
            assert unit.page == m["page"]


def test_fr_doc_05_form_feed_starts_a_page_and_headings_build_sections() -> None:
    doc = _parse("Title\n\nIntro para.\n\fSecond\n\nBody one.\nstill body.\n")
    assert [(u.kind, u.page, u.section_path) for u in doc.units] == [
        ("title", 1, ["Title"]),
        ("paragraph", 1, ["Title"]),
        ("heading", 2, ["Title", "Second"]),
        ("paragraph", 2, ["Title", "Second"]),
    ]


def test_fr_doc_05_markdown_headings() -> None:
    doc = _parse("# A\n\ntext\n\n## B\n\nmore\n\n# C\n\nend", "text/markdown")
    assert [u.section_path for u in doc.units if u.kind == "paragraph"] == [
        ["A"],
        ["A", "B"],
        ["C"],
    ]


def test_fr_doc_05_crlf_is_normalised() -> None:
    doc = parse_text(b"One\r\n\r\nTwo\r\n", uri="m", sha256="0", media_type="text/plain")
    assert [u.text for u in doc.units] == ["One", "Two"]


@settings(max_examples=200, deadline=None)
@given(st.text(alphabet=st.sampled_from(list("ab \n\t\f.é")), max_size=200))
def test_fr_doc_05_offsets_always_locate_the_unit(text: str) -> None:
    doc = _parse(text)
    for unit in doc.units:
        assert doc.text[unit.start : unit.end] == unit.text
        assert unit.text.strip() == unit.text
    assert [u.start for u in doc.units] == sorted(u.start for u in doc.units)
