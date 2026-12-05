"""Docling adapter for PDF and DOCX (TC-8, FR-DOC-03, FR-DOC-05, FR-DOC-06; ADR 0006).

Imported only inside the parse subprocess, so the MCP server never loads Docling or torch
(TC-12). Verified against docling 2.154:

- ``pdf_pipeline="native"`` (default) uses ``NativePdfPipeline``: no models, one item per
  text line with its page and bounding box. Lines are joined into paragraphs by vertical gap.
- ``pdf_pipeline="standard"`` uses the layout model (reading order, headings, tables); the
  model must be allowed by the licence policy (models registry).
- DOCX: Docling's Word backend reports no pages, so pages are read from Word's own markers
  (explicit page breaks and ``lastRenderedPageBreak``) with python-docx and matched to
  Docling's items in order.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, cast

from textloom.documents import ParsedDocument, TextUnit, UnitKind
from textloom.stages import language as lang_id

_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


class _Builder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.units: list[TextUnit] = []
        self.length = 0

    def add(self, kind: UnitKind, text: str, page: int | None, section: list[str]) -> None:
        text = text.strip()
        if not text:
            return
        if self.parts:
            self.parts.append("\n\n")
            self.length += 2
        start = self.length
        self.parts.append(text)
        self.length += len(text)
        self.units.append(
            TextUnit(
                index=len(self.units),
                kind=kind,
                text=text,
                page=page,
                section_path=list(section),
                start=start,
                end=self.length,
            )
        )

    @property
    def text(self) -> str:
        return "".join(self.parts)


def _converter(media_type: str, pdf_pipeline: str) -> Any:
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter, PdfFormatOption

    if media_type == "application/pdf":
        if pdf_pipeline == "native":
            from docling.datamodel.pipeline_options import NativePdfPipelineOptions
            from docling.pipeline.native_pdf_pipeline import NativePdfPipeline

            option = PdfFormatOption(
                pipeline_cls=NativePdfPipeline, pipeline_options=NativePdfPipelineOptions()
            )
        else:
            from docling.datamodel.pipeline_options import PdfPipelineOptions

            option = PdfFormatOption(
                pipeline_options=PdfPipelineOptions(do_ocr=False, do_table_structure=False)
            )
        return DocumentConverter(
            allowed_formats=[InputFormat.PDF], format_options={InputFormat.PDF: option}
        )
    return DocumentConverter(allowed_formats=[InputFormat.DOCX])


def _docx_pages(path: Path) -> list[tuple[str, int]]:
    """(normalised paragraph text, page) in body order, from Word's page markers."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    from xml.etree import ElementTree as ET

    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))  # noqa: S314
    page = 1
    out: list[tuple[str, int]] = []
    for para in root.iter(f"{ns}p"):
        texts: list[str] = []
        para_page = page
        seen_text = False
        for el in para.iter():
            if el.tag == f"{ns}t" and el.text:
                texts.append(el.text)
                seen_text = True
            elif (el.tag == f"{ns}br" and el.get(f"{ns}type") == "page") or (
                el.tag == f"{ns}lastRenderedPageBreak"
            ):
                page += 1
                if not seen_text:
                    para_page = page
        out.append((_norm("".join(texts)), para_page))
    return out


def parse_docling(
    path: Path, *, uri: str, sha256: str, media_type: str, pdf_pipeline: str = "native"
) -> ParsedDocument:
    from docling_core.types.doc.items.table.table import TableItem
    from docling_core.types.doc.items.text import SectionHeaderItem, TextItem, TitleItem

    result = _converter(media_type, pdf_pipeline).convert(str(path))
    doc = result.document
    builder = _Builder()
    section: list[tuple[int, str]] = []
    tables = 0
    docx_pages = _docx_pages(path) if media_type != "application/pdf" else []
    cursor = 0
    current_page = 1

    def page_for(item: Any) -> int | None:
        nonlocal cursor, current_page
        prov = cast(list[Any], getattr(item, "prov", None) or [])
        if prov:
            return int(prov[0].page_no)
        if not docx_pages:
            return None
        target = _norm(getattr(item, "text", ""))
        for i in range(cursor, len(docx_pages)):
            if docx_pages[i][0] == target:
                cursor = i + 1
                current_page = docx_pages[i][1]
                break
        return current_page

    pending: list[str] = []
    pending_page: int | None = None
    last_bottom: float | None = None
    last_height = 0.0

    def flush() -> None:
        nonlocal pending, pending_page
        if pending:
            builder.add("paragraph", " ".join(pending), pending_page, [s[1] for s in section])
        pending, pending_page = [], None

    for item, _level in doc.iterate_items():
        if isinstance(item, TableItem):
            flush()
            tables += 1
            builder.add(
                "table", item.export_to_markdown(doc), page_for(item), [s[1] for s in section]
            )
            continue
        if not isinstance(item, TextItem):
            continue
        page = page_for(item)
        if isinstance(item, TitleItem | SectionHeaderItem):
            flush()
            level = 1 if isinstance(item, TitleItem) else 1 + int(getattr(item, "level", 1))
            section = [s for s in section if s[0] < level] + [(level, item.text.strip())]
            builder.add(
                "title" if level == 1 else "heading", item.text, page, [s[1] for s in section]
            )
            last_bottom = None
            continue
        prov = item.prov[0] if item.prov else None
        if media_type == "application/pdf" and pdf_pipeline == "native" and prov is not None:
            top, bottom = float(prov.bbox.t), float(prov.bbox.b)
            height = abs(top - bottom)
            same_para = (
                pending
                and pending_page == page
                and last_bottom is not None
                and abs(last_bottom - top) < 0.6 * max(height, last_height)
            )
            if not same_para:
                flush()
                pending_page = page
            pending.append(item.text.strip())
            last_bottom, last_height = bottom, height
            continue
        flush()
        builder.add("paragraph", item.text, page, [s[1] for s in section])
    flush()

    text = builder.text
    pages = (
        int(doc.num_pages())
        if media_type == "application/pdf"
        else (max((u.page or 1) for u in builder.units) if builder.units else 1)
    )
    language, shares, units = lang_id.annotate(builder.units, text)
    return ParsedDocument(
        uri=uri,
        sha256=sha256,
        media_type=media_type,
        parser=f"docling-{pdf_pipeline}" if media_type == "application/pdf" else "docling-docx",
        text=text,
        units=units,
        pages=pages,
        language=language,
        languages=shares,
        tables=tables,
    )
