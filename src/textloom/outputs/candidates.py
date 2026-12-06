"""Candidates as stable JSON and CSV (FR-OUT-02; ADR 0016).

Lakeloom imports RDF, not CSV, so the CSV follows the columns of Lakeloom's own
``glossary.csv`` deliverable (term, definition, synonyms, scope_note, broader, related) with
Textloom's columns appended (candidate id, kind, stage, mark, support, confidence, evidence).
Multi-valued cells use "; " like Lakeloom. Definitions stay empty (FR-CAN-05). Cells that
a spreadsheet would read as formulas are neutralised (``outputs/tables.safe_cell``).
"""

from __future__ import annotations

import csv
import io
import json

from textloom.core import review
from textloom.core.services import Services
from textloom.core.workspaces import get_workspace_row
from textloom.outputs.tables import safe_cell

HEADER = [
    "term",
    "definition",
    "synonyms",
    "scope_note",
    "broader",
    "related",
    "candidate_id",
    "kind",
    "stage",
    "mark",
    "support_documents",
    "occurrences",
    "confidence",
    "evidence",
]


def _short(iri: str | None) -> str:
    return (iri or "").rsplit("/", 1)[-1].replace("%20", " ")


def candidates_json(services: Services, workspace: str) -> str:
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = review.latest_job(s, ws.id)
        marks = review.current_marks(s, ws.id)
        cands = review.job_candidates(s, job.id) if job else []
    data = [
        {**c.model_dump(mode="json"), "mark": marks[c.key].mark if c.key in marks else None}
        for c in cands
    ]
    return json.dumps(
        {"workspace": ws.id, "job": job.id if job else None, "candidates": data},
        indent=2,
        sort_keys=True,
        ensure_ascii=False,
    )


def candidates_csv(services: Services, workspace: str) -> str:
    with services.db.session() as s:
        ws = get_workspace_row(s, workspace)
        job = review.latest_job(s, ws.id)
        marks = review.current_marks(s, ws.id)
        cands = review.job_candidates(s, job.id) if job else []
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    for c in cands:
        ev = "; ".join(f"{e.document}#page={e.page};chars={e.start}-{e.end}" for e in c.evidence)
        term = c.label if c.kind in ("term", "broader") and not c.concept else _short(c.concept)
        row: list[object] = [
            term,
            "",
            c.label if c.kind == "synonym" else "",
            "",
            _short(c.parent) if c.kind in ("term", "broader") else "",
            _short(c.other) if c.kind == "related" else "",
            c.key,
            c.kind,
            c.stage,
            marks[c.key].mark if c.key in marks else "",
            c.support_documents,
            c.occurrences,
            c.confidence,
            ev,
        ]
        w.writerow([safe_cell(v) for v in row])
    return buf.getvalue()
