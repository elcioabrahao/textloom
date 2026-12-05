"""Built-in parser for TXT and Markdown (FR-DOC-03, FR-DOC-05).

Pure Python, no native code: paragraphs are blocks separated by blank lines; a form feed
starts a new page; Markdown ``#`` headings (and, in TXT, the first line and single-line
blocks right after a form feed) are headings that build the section path.
"""

from __future__ import annotations

import re

from textloom.documents import ParsedDocument, TextUnit, UnitKind
from textloom.stages import language as lang_id

_BLOCK = re.compile(r"[^\n\f](?:[^\f]*?)(?=\n[ \t]*\n|\f|\Z)", re.DOTALL)
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("latin-1")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_text(data: bytes, *, uri: str, sha256: str, media_type: str) -> ParsedDocument:
    text = decode(data)
    markdown = media_type == "text/markdown"
    units: list[TextUnit] = []
    section: list[tuple[int, str]] = []  # (level, title)
    page = 1
    page_start_block = True
    pos = 0
    for match in _BLOCK.finditer(text):
        # Count form feeds between the previous block and this one.
        feeds = text.count("\f", pos, match.start())
        if feeds:
            page += feeds
            page_start_block = True
        pos = match.end()
        raw = match.group(0)
        stripped = raw.rstrip()
        if not stripped.strip():
            continue
        start = match.start() + (len(raw) - len(raw.lstrip()))
        end = match.start() + len(stripped)
        block = text[start:end]
        kind: UnitKind = "paragraph"
        level = 0
        heading = _MD_HEADING.match(block) if markdown else None
        if heading is not None:
            kind, level = "heading", len(heading.group(1))
        elif not markdown and not units:
            kind, level = "title", 1
        elif not markdown and page_start_block and "\n" not in block and len(block) < 120:
            kind, level = "heading", 2
        if kind in ("title", "heading"):
            title = heading.group(2) if heading is not None else block
            section = [s for s in section if s[0] < level] + [(level, title)]
        units.append(
            TextUnit(
                index=len(units),
                kind=kind,
                text=block,
                page=page,
                section_path=[s[1] for s in section],
                start=start,
                end=end,
            )
        )
        page_start_block = False
    language, shares, units = lang_id.annotate(units, text)
    return ParsedDocument(
        uri=uri,
        sha256=sha256,
        media_type=media_type,
        parser="text",
        text=text,
        units=units,
        pages=page,
        language=language,
        languages=shares,
    )
