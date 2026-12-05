"""Document models shared by parsing, evidence and outputs (FR-DOC-04, FR-DOC-05).

Offsets are character offsets into ``ParsedDocument.text`` (the canonical text). For TXT/MD
the canonical text is the decoded source with ``\\r\\n`` normalised to ``\\n``, so offsets
also locate the passage in the original file. For PDF/DOCX it is the text units joined by a
blank line. In both cases ``text[u.start:u.end] == u.text`` for every unit (ADR 0006).
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field

from textloom.errors import UnsupportedFormatError

MEDIA_TYPES: dict[str, str] = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
TEXT_MEDIA_TYPES = frozenset({"text/plain", "text/markdown"})

UnitKind = Literal["title", "heading", "paragraph", "table"]


class TextUnit(BaseModel):
    index: int
    kind: UnitKind = "paragraph"
    text: str
    page: int | None
    section_path: list[str] = Field(default_factory=list)
    start: int
    end: int
    #: ISO 639-1 code of this unit's language (FR-DOC-04, ADR 0028); None when unknown.
    language: str | None = None


class ParsedDocument(BaseModel):
    uri: str
    sha256: str
    media_type: str
    parser: str
    text: str
    units: list[TextUnit]
    pages: int | None
    language: str | None
    tables: int = 0
    #: Share of letters per language, largest first (mixed-language documents; ADR 0028).
    languages: dict[str, float] = Field(default_factory=dict[str, float])


def media_type_for(uri: str) -> str:
    suffix = PurePosixPath(uri).suffix.lower()
    media_type = MEDIA_TYPES.get(suffix)
    if media_type is None:
        raise UnsupportedFormatError(
            f"{uri}: format {suffix or '(none)'} is not supported",
            hint="Supported formats are .txt, .md, .pdf (with a text layer) and .docx.",
            details={"uri": uri, "suffix": suffix},
        )
    return media_type


def is_supported(uri: str) -> bool:
    return PurePosixPath(uri).suffix.lower() in MEDIA_TYPES
