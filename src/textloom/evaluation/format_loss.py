"""Format-loss test (FR-EVAL-04; ADR 0025).

Text2KGBench is plain text. This test renders the sentences of each benchmark ontology as one
short document, in plain text and in several PDF and DOCX layouts, parses each rendering with
the normal parse stage (Docling in its isolated child process), runs the same pipeline system
on it, and reports the F1 drop of every layout against the plain-text rendering.

- **Documents**: one per ontology. A title (the ontology's title), then paragraphs of
  ``per_paragraph`` benchmark sentences in benchmark order.
- **Layouts**: ``txt`` (the reference), and for PDF and DOCX: ``1col``; ``2col`` (two text
  columns); ``headers`` (a running header and a page-number footer, a page break after each
  paragraph, so furniture text sits between paragraphs in the reading order); ``table`` (each
  paragraph in a cell of a two-column table, the other cell a row number).
- **Scoring**: each predicted fact is attributed back to benchmark sentences through its
  evidence: every parsed sentence it was read in (a document states a fact once, with one
  piece of evidence per sentence), matched to the benchmark sentence it covers; when a parser
  merged sentences, the one that holds the fact's subject and object. Then the per-sentence
  Text2KGBench metric of the main harness applies unchanged. A fact that matches no benchmark
  sentence is counted as unattributed and reported separately (lost to the score, like a
  parse error).
- **Parse fidelity**: the share of benchmark sentences found whole (after normalising case,
  punctuation and spaces) in the parsed text.

The reference is the plain-text *document*, not the sentence-by-sentence benchmark run: whole
documents give the pipeline cross-sentence context (reference resolution), so the absolute
F1 differs a little from the main report; only the drop measures the formats.
"""

from __future__ import annotations

import io
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from textloom.documents import ParsedDocument
from textloom.evaluation.metrics import (
    OntologyScore,
    Triple,
    global_average,
    score_sentence,
)
from textloom.evaluation.text2kgbench import Item, Sentence

FORMATS = ("pdf", "docx")
STYLES = ("1col", "2col", "headers", "table")
LAYOUTS = ("txt", *(f"{f}-{s}" for f in FORMATS for s in STYLES))
MEDIA_TYPES = {
    "txt": "text/plain",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
HEADER = "Format-loss test"

_WORD = re.compile(r"\w+")


def norm(text: str) -> str:
    """Lower case, words only, single spaces: line breaks and punctuation do not count."""
    return " ".join(_WORD.findall(text.lower()))


@dataclass(frozen=True)
class SourceDoc:
    title: str
    paragraphs: list[list[Sentence]]

    @property
    def sentences(self) -> list[Sentence]:
        return [s for p in self.paragraphs for s in p]

    def paragraph_texts(self) -> list[str]:
        return [" ".join(s.text.strip() for s in p) for p in self.paragraphs]


def source_doc(item: Item, per_paragraph: int = 3) -> SourceDoc:
    sents = item.sentences
    paras = [sents[i : i + per_paragraph] for i in range(0, len(sents), per_paragraph)]
    return SourceDoc(title=item.ontology.title or item.ontology.id, paragraphs=paras)


# ------------------------------------------------------------------------------- rendering


def render(doc: SourceDoc, layout: str) -> bytes:
    """The document in ``layout`` (see ``LAYOUTS``). Deterministic bytes for PDF and TXT."""
    if layout == "txt":
        return ("\n\n".join([doc.title, *doc.paragraph_texts()]) + "\n").encode("utf-8")
    fmt, style = layout.split("-", 1)
    if style not in STYLES or fmt not in FORMATS:
        raise ValueError(f"unknown layout {layout!r}; use one of {list(LAYOUTS)}")
    return _pdf(doc, style) if fmt == "pdf" else _docx(doc, style)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _pdf(doc: SourceDoc, style: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        PageBreak,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )

    styles = getSampleStyleSheet()
    body, title = styles["BodyText"], styles["Title"]
    width, height = A4
    margin = 2 * cm
    buf = io.BytesIO()

    def furniture(canvas: Any, document: Any) -> None:
        if style != "headers":
            return
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        canvas.drawString(margin, height - 1.2 * cm, f"{HEADER} — {doc.title}")
        canvas.drawRightString(width - margin, 1.2 * cm, f"Page {document.page}")
        canvas.restoreState()

    inner_w, inner_h = width - 2 * margin, height - 2 * margin
    if style == "2col":
        gap = 0.8 * cm
        col = (inner_w - gap) / 2
        frames = [
            Frame(margin, margin, col, inner_h, id="left"),
            Frame(margin + col + gap, margin, col, inner_h, id="right"),
        ]
    else:
        frames = [Frame(margin, margin, inner_w, inner_h, id="body")]
    template = BaseDocTemplate(
        buf, pagesize=A4, invariant=1, title=doc.title, author="Textloom format-loss test"
    )
    template.addPageTemplates([PageTemplate(id="page", frames=frames, onPage=furniture)])

    story: list[Any] = [Paragraph(_escape(doc.title), title), Spacer(1, 6)]
    texts = doc.paragraph_texts()
    if style == "table":
        rows = [["#", "Text"]] + [
            [str(i + 1), Paragraph(_escape(t), body)] for i, t in enumerate(texts)
        ]
        table = Table(rows, colWidths=[1.2 * cm, inner_w - 1.2 * cm])
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, "#000000"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(table)
    else:
        for i, t in enumerate(texts):
            if style == "headers" and i:
                story.append(PageBreak())
            story += [Paragraph(_escape(t), body), Spacer(1, 6)]
    template.build(story)
    return buf.getvalue()


def _docx(doc: SourceDoc, style: str) -> bytes:
    import datetime as dt

    import docx
    import docx.oxml as docx_oxml
    from docx.enum.text import WD_BREAK
    from docx.oxml.ns import qn

    oxml: Any = cast(Any, docx_oxml).OxmlElement
    document = docx.Document()
    props = document.core_properties
    fixed = dt.datetime(2026, 12, 5, tzinfo=dt.UTC)
    props.author, props.title, props.created, props.modified = (
        "Textloom format-loss test",
        doc.title,
        fixed,
        fixed,
    )
    section = document.sections[0]
    if style == "2col":
        sect_pr: Any = section._sectPr  # pyright: ignore[reportPrivateUsage]
        cols: Any = sect_pr.find(qn("w:cols"))
        if cols is None:
            cols = oxml("w:cols")
            sect_pr.append(cols)
        cols.set(qn("w:num"), "2")
        cols.set(qn("w:space"), "454")
    if style == "headers":
        section.header.paragraphs[0].text = f"{HEADER} — {doc.title}"
        footer = section.footer.paragraphs[0]
        footer.add_run("Page ")
        run = footer.add_run()
        for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
            if kind:
                el: Any = oxml("w:fldChar")
                el.set(qn("w:fldCharType"), kind)
            else:
                el = oxml("w:instrText")
                el.text = text
            run_el: Any = run._r  # pyright: ignore[reportPrivateUsage]
            run_el.append(el)
    document.add_heading(doc.title, level=0)
    texts = doc.paragraph_texts()
    if style == "table":
        table = document.add_table(rows=1 + len(texts), cols=2)
        table.style = "Table Grid"
        table.cell(0, 0).text, table.cell(0, 1).text = "#", "Text"
        for i, t in enumerate(texts, start=1):
            table.cell(i, 0).text, table.cell(i, 1).text = str(i), t
    else:
        for i, t in enumerate(texts):
            p = document.add_paragraph(t)
            if style == "headers" and i < len(texts) - 1:
                p.add_run().add_break(WD_BREAK.PAGE)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------------------ attribution


def attribute(
    passage: str, subject: str, obj: str, sentences: Sequence[Sentence], min_overlap: float = 0.5
) -> Sentence | None:
    """The benchmark sentence a fact read in ``passage`` comes from, or None.

    Each sentence is ranked by: holds the subject, holds the object, then the share of its words
    found in the passage. A sentence with less than ``min_overlap`` of its words in the passage
    never matches."""
    p_words = set(norm(passage).split())
    s_norm, o_norm = norm(subject), norm(obj)
    best: tuple[tuple[bool, bool, float], Sentence] | None = None
    for sent in sentences:
        text = norm(sent.text)
        words = text.split()
        if not words:
            continue
        overlap = sum(1 for w in words if w in p_words) / len(words)
        if overlap < min_overlap:
            continue
        key = (bool(s_norm) and s_norm in text, bool(o_norm) and o_norm in text, overlap)
        if best is None or key > best[0]:
            best = (key, sent)
    return best[1] if best else None


def intact_share(sentences: Sequence[Sentence], parsed_text: str) -> float:
    if not sentences:
        return 1.0
    text = norm(parsed_text)
    return sum(1 for s in sentences if norm(s.text) in text) / len(sentences)


# --------------------------------------------------------------------------------- scoring


@dataclass
class LayoutResult:
    system: str
    layout: str
    per_ontology: list[OntologyScore] = field(default_factory=list[OntologyScore])
    intact: list[float] = field(default_factory=list[float])
    unattributed: int = 0
    predicted: int = 0
    failed: list[str] = field(default_factory=list[str])
    parse_seconds: float = 0.0

    def summary(self) -> dict[str, Any]:
        g = global_average(self.per_ontology)
        return {
            **g,
            "intact": round(sum(self.intact) / len(self.intact), 4) if self.intact else 0.0,
            "unattributed": self.unattributed,
            "predicted": self.predicted,
            "failed": len(self.failed),
            "parse_seconds": round(self.parse_seconds, 2),
        }


# (ParsedDocument) -> (facts, parsed sentences as (index, start, end)), from a pipeline run.
Runner = Callable[[ParsedDocument], tuple[list[Any], dict[int, tuple[int, int]]]]
SurfaceFn = Callable[[Any], str]


def score_document(
    item: Item,
    src: SourceDoc,
    parsed: ParsedDocument | None,
    run: Runner,
    surface: SurfaceFn,
    result: LayoutResult,
) -> None:
    """Run one parsed rendering and add its per-sentence scores to ``result``."""
    prefix_end = "prop/"
    labels = [c["label"] for c in item.ontology.concepts]
    predicted: dict[str, list[Triple]] = {s.id: [] for s in src.sentences}
    if parsed is not None:
        result.intact.append(intact_share(src.sentences, parsed.text))
        facts, spans = run(parsed)
        for f in facts:
            if f.status == "rejected" or f.kind == "class_assertion":
                continue
            result.predicted += 1
            obj = surface(f)
            # A fact read in several sentences has one piece of evidence per sentence: it
            # counts for every benchmark sentence it was read in.
            passages = [_passage(parsed.text, spans, e) for e in f.evidence]
            if not passages and f.sentence in spans:
                lo, hi = spans[f.sentence]
                passages = [parsed.text[lo:hi]]
            hits = {
                sent.id
                for passage in passages
                if (sent := attribute(passage, f.subject_label, obj, src.sentences)) is not None
            }
            if not hits:
                result.unattributed += 1
                continue
            pred = f.predicate.rsplit(prefix_end, 1)[-1]
            for sid in hits:
                predicted[sid].append((f.subject_label, pred, obj))
    else:
        result.intact.append(0.0)
    score = OntologyScore(ontology=item.ontology.id, sentences=len(src.sentences))
    for s in src.sentences:
        score.scores.append(
            score_sentence(
                s.triples, predicted[s.id], s.text, item.ontology.relation_labels, labels
            )
        )
    result.per_ontology.append(score)


def _passage(text: str, spans: dict[int, tuple[int, int]], evidence: Any) -> str:
    """The parsed sentence that holds a piece of evidence, else the evidence itself."""
    for lo, hi in spans.values():
        if lo <= evidence.start < hi:
            return text[lo:hi]
    return str(evidence.exact)


Parser = Callable[[bytes, str, str], ParsedDocument]


def run_format_loss(
    items: Sequence[Item],
    systems: Sequence[str],
    layouts: Sequence[str],
    *,
    parse: Parser,
    runners: dict[str, Callable[[Item], Runner]],
    surface: SurfaceFn,
    per_paragraph: int = 3,
    progress: Callable[[str], None] | None = None,
) -> dict[str, dict[str, LayoutResult]]:
    """``{system: {layout: result}}``. Each rendering is parsed once and shared by systems."""
    from textloom.errors import TextloomError

    out = {s: {lay: LayoutResult(system=s, layout=lay) for lay in layouts} for s in systems}
    for item in items:
        src = source_doc(item, per_paragraph)
        item_runners = {s: runners[s](item) for s in systems}
        for layout in layouts:
            fmt = layout.split("-", 1)[0]
            data = render(src, layout)
            uri = f"format-loss:{item.ontology.id}.{layout}.{fmt}"
            t0 = time.perf_counter()
            parsed: ParsedDocument | None
            try:
                parsed = parse(data, uri, MEDIA_TYPES[fmt])
                parsed = parsed.model_copy(update={"language": "en"})
            except TextloomError as exc:
                parsed = None
                for s in systems:
                    out[s][layout].failed.append(f"{item.ontology.id}: {exc}")
            seconds = time.perf_counter() - t0
            for s in systems:
                out[s][layout].parse_seconds += seconds
                score_document(item, src, parsed, item_runners[s], surface, out[s][layout])
        if progress:
            progress(f"format-loss {item.ontology.id}: {len(layouts)} layouts")
    return out


def report_markdown(
    results: dict[str, dict[str, LayoutResult]], version: str, subset: str, dataset: str
) -> str:
    lines = [
        f"# Format-loss test — Text2KGBench subset `{subset}` — Textloom {version}",
        "",
        f"- Dataset: Text2KGBench commit `{dataset}`; data not redistributed (ADR 0012). "
        "The sentences of each ontology are rendered as one document (title, paragraphs of "
        "three sentences) in every layout and parsed by the normal parse stage (FR-EVAL-04, "
        "ADR 0025).",
        "- ΔF1 is against the `txt` rendering of the same documents through the same system. "
        "Intact: share of benchmark sentences found whole in the parsed text. Unattributed: "
        "predicted facts whose evidence matches no benchmark sentence.",
        "",
        "| System | Layout | P | R | F1 | ΔF1 vs txt | Intact | Unattributed / predicted "
        "| Failed docs | Parse s |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for system, by_layout in results.items():
        ref = by_layout.get("txt")
        ref_f1 = ref.summary()["f1"] if ref else None
        for layout, res in by_layout.items():
            r = res.summary()
            delta = "—" if ref_f1 is None or layout == "txt" else f"{r['f1'] - ref_f1:+.3f}"
            lines.append(
                f"| {system} | {layout} | {r['p']:.3f} | {r['r']:.3f} | {r['f1']:.3f} | "
                f"{delta} | {r['intact']:.0%} | {r['unattributed']} / {r['predicted']} | "
                f"{r['failed']} | {r['parse_seconds']} |"
            )
    return "\n".join(lines) + "\n"
