"""M0 exit gate, part 1: PDF and DOCX fixtures parse with page and offsets (FR-DOC-05).

Marked ``models``: needs the ``nlp`` extra (Docling). The native PDF pipeline loads no model.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest

from tests.conftest import DOCS
from textloom.config import LicencePolicy, ParsingConfig
from textloom.documents import media_type_for
from textloom.errors import LicenceBlockedError
from textloom.stages.parse import ParseLimits, parse_bytes
from textloom.stages.parse_text import parse_text

pytestmark = pytest.mark.models


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _parse(name: str):
    data = (DOCS / name).read_bytes()
    return parse_bytes(
        data,
        uri=f"file://{DOCS / name}",
        sha256=hashlib.sha256(data).hexdigest(),
        media_type=media_type_for(name),
        parsing=ParsingConfig(),
        limits=ParseLimits(10**8, 2000),
        licences=LicencePolicy(),
    )


@pytest.mark.parametrize("fmt", ["pdf", "docx"])
def test_fr_doc_05_pdf_docx_match_txt_pages_and_offsets(fmt: str, gold: dict[str, Any]) -> None:
    for name, expected in gold["documents"].items():
        doc = _parse(f"{name}.{fmt}")
        txt = parse_text(
            (DOCS / f"{name}.txt").read_bytes(), uri="t", sha256="0", media_type="text/plain"
        )
        assert doc.pages == expected["pages"], name
        for unit in doc.units:
            assert doc.text[unit.start : unit.end] == unit.text
        assert [(_norm(u.text), u.page) for u in doc.units] == [
            (_norm(u.text), u.page) for u in txt.units
        ], name
        # Every gold mention is found on the right page.
        for m in expected["mentions"]:
            pages = [u.page for u in doc.units if m["surface"] in u.text]
            assert m["page"] in pages, (name, m)


def test_fr_doc_05_docx_keeps_section_paths() -> None:
    doc = _parse("02-wrappers.docx")
    assert doc.units[-1].section_path == ["Choosing a Wrapper", "Wrapper Colors"]


def test_fr_lic_02_standard_pdf_pipeline_needs_allowed_model() -> None:
    data = (DOCS / "01-vitolas.pdf").read_bytes()
    with pytest.raises(LicenceBlockedError):
        parse_bytes(
            data,
            uri="f",
            sha256="0",
            media_type="application/pdf",
            parsing=ParsingConfig(pdf_pipeline="standard"),
            limits=ParseLimits(10**8, 2000),
            licences=LicencePolicy(allow=("MIT",)),
        )
