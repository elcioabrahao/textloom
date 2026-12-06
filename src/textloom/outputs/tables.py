"""Facts as a table people can open in a spreadsheet (FR-OUT-08, ADR 0029).

One row per fact, with labels next to IRIs, the review decision and the first piece of
evidence (document, page, offsets, quoted passage). Cells that a spreadsheet would read as a
formula (``=``, ``+``, ``-``, ``@``, tab, carriage return at the start) are prefixed with an
apostrophe: document text must never run as a formula (OWASP CSV injection).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping

from textloom.ontology.profile import Profile
from textloom.pipeline.model import Fact

FACT_HEADER = [
    "fact_id",
    "status",
    "review",
    "subject",
    "subject_label",
    "predicate",
    "predicate_label",
    "object",
    "object_label",
    "datatype",
    "confidence",
    "extractors",
    "violated_rule",
    "document",
    "page",
    "start",
    "end",
    "passage",
]
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: object) -> object:
    """Neutralise spreadsheet formulas in text cells; numbers pass unchanged."""
    if isinstance(value, str) and value.startswith(_FORMULA):
        return "'" + value
    return value


def predicate_labels(profile: Profile | None) -> dict[str, str]:
    if profile is None:
        return {}
    out = {r.iri: r.label for r in profile.body.relations}
    out.update({v.iri: v.label for v in profile.body.values})
    out["http://www.w3.org/1999/02/22-rdf-syntax-ns#type"] = "type"
    return out


def facts_csv(
    facts: Iterable[Fact],
    profile: Profile | None = None,
    decisions: Mapping[str, str] | None = None,
) -> str:
    labels = predicate_labels(profile)
    decisions = decisions or {}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(FACT_HEADER)
    for f in facts:
        ev = f.evidence[0]
        row: list[object] = [
            f.id,
            f.status,
            decisions.get(f.id, ""),
            f.subject,
            f.subject_label,
            f.predicate,
            labels.get(f.predicate, f.predicate.rsplit("/", 1)[-1].rsplit("#", 1)[-1]),
            f.object,
            f.object_label,
            f.datatype or "",
            round(f.confidence, 4),
            "; ".join(f.extractors),
            f.violated_rule or "",
            ev.document,
            "" if ev.page is None else ev.page,
            ev.start,
            ev.end,
            ev.exact,
        ]
        w.writerow([safe_cell(v) for v in row])
    return buf.getvalue()
