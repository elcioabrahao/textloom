"""Render the TXT fixtures in ``tests/fixtures/docs`` to PDF and DOCX (NFR-TST-02).

Layout rules, so parsers can be checked against the TXT source:

- the first line is the title (a heading); a line right after a form feed is a section heading;
- paragraphs are separated by blank lines; lines inside a paragraph are joined with spaces;
- a form feed (``\\f``) starts a new page.

Usage::

    uv run python scripts/make_fixture_docs.py [--dir tests/fixtures/docs]
"""

from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

FIXED_DATE = dt.datetime(2026, 11, 29, tzinfo=dt.UTC)


@dataclass(frozen=True)
class Block:
    kind: str  # "title" | "heading" | "para"
    text: str


def blocks(text: str) -> list[list[Block]]:
    """Split TXT into pages of blocks."""
    pages: list[list[Block]] = []
    for p_index, page in enumerate(text.split("\f")):
        out: list[Block] = []
        paras = [p for p in page.strip("\n").split("\n\n") if p.strip()]
        for i, para in enumerate(paras):
            joined = " ".join(line.strip() for line in para.strip().splitlines())
            if i == 0 and p_index == 0:
                out.append(Block("title", joined))
            elif i == 0 and p_index > 0 and "\n" not in para.strip():
                out.append(Block("heading", joined))
            else:
                out.append(Block("para", joined))
        pages.append(out)
    return pages


def to_pdf(pages: list[list[Block]], path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    style = {"title": styles["Title"], "heading": styles["Heading2"], "para": styles["BodyText"]}
    story: list[object] = []
    for i, page in enumerate(pages):
        if i:
            story.append(PageBreak())
        for b in page:
            story.append(Paragraph(_escape(b.text), style[b.kind]))
            story.append(Spacer(1, 6))
    doc = SimpleDocTemplate(
        str(path), pagesize=A4, invariant=1, title=path.stem, author="Textloom fixtures"
    )
    doc.build(story)  # pyright: ignore[reportArgumentType]


def to_docx(pages: list[list[Block]], path: Path) -> None:
    import docx
    from docx.enum.text import WD_BREAK

    document = docx.Document()
    props = document.core_properties
    props.author = "Textloom fixtures"
    props.created = FIXED_DATE
    props.modified = FIXED_DATE
    props.title = path.stem
    for i, page in enumerate(pages):
        if i:
            document.paragraphs[-1].add_run().add_break(WD_BREAK.PAGE)
        for b in page:
            if b.kind == "title":
                document.add_heading(b.text, level=0)
            elif b.kind == "heading":
                document.add_heading(b.text, level=1)
            else:
                document.add_paragraph(b.text)
    document.save(str(path))


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=Path("tests/fixtures/docs"))
    args = parser.parse_args()
    for txt in sorted(args.dir.glob("*.txt")):
        pages = blocks(txt.read_text(encoding="utf-8"))
        to_pdf(pages, txt.with_suffix(".pdf"))
        to_docx(pages, txt.with_suffix(".docx"))
        print(f"{txt.name}: {len(pages)} page(s) -> .pdf, .docx")


if __name__ == "__main__":
    main()
