"""Where in the pipeline each gold triple is lost (M3 item 2; FR-EVAL-03 diagnostics).

For every gold triple of a sentence, the first stage that lost it:

1. ``subject_not_found``: no mention (or value) matches the gold subject;
2. ``object_not_found``: no mention or value matches the gold object;
3. ``no_candidate_for_pair``: both were found, no relation candidate links them;
4. ``candidate_other_relation``: candidates link them, none with the gold relation;
5. ``dropped_after_candidate``: the right candidate was made, but no valid fact came of it
   (validation rejected it, or it lost a conflict);
6. ``span_or_value_mismatch``: a valid fact has the gold relation and matching spans, but not
   the gold's exact subject or object form, so the metric does not count it;
7. ``correct``: the metric counts it.

Spans match loosely (same normalised text, or one containing the other; numbers by value),
so a stage is only blamed when the entity is really absent. Relations match exactly. Pure
function of the pipeline context; nothing in the pipeline changes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

from textloom.evaluation.metrics import Triple, norm_part, triple_key

STAGES = (
    "subject_not_found",
    "object_not_found",
    "no_candidate_for_pair",
    "candidate_other_relation",
    "dropped_after_candidate",
    "span_or_value_mismatch",
    "correct",
)


_LEADING_NUMBER = re.compile(r"\s*[-+]?\d[\d,]*(?:\.\d+)?")


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", "").strip().strip('"'))
    except ValueError:
        return None


def _forms(item: Any) -> list[str]:
    """Normalised surface forms of a mention or a value."""
    forms = [norm_part(str(getattr(item, "text", "") or ""))]
    value = getattr(item, "value", None)
    if value is not None:
        forms.append(norm_part(str(value)))
    return [f for f in forms if f]


def matches(gold: str, item: Any) -> bool:
    g = norm_part(gold.strip().strip('"'))
    if not g:
        return False
    for f in _forms(item):
        if f == g or g in f or f in g:
            return True
    gn = _number(gold)
    if gn is None:
        return False
    value = getattr(item, "value", None)
    if isinstance(value, int | float) and not isinstance(value, bool) and float(value) == gn:
        return True
    lead = _LEADING_NUMBER.match(str(getattr(item, "text", "") or ""))
    return lead is not None and _number(lead.group(0)) == gn


def _rel_key(label: str) -> str:
    return norm_part(label.replace(" ", "_"))


def _label_item(text: str) -> Any:
    class _L:
        def __init__(self, t: str) -> None:
            self.text = t
            self.value = None

    return _L(text)


def funnel(
    ctx: Any,
    gold: Iterable[Triple],
    prefix: str,
    predicted: Sequence[Triple] | None = None,
) -> list[str]:
    """The stage that lost each gold triple, in order. ``predicted`` are the triples the
    metric sees (defaults to the non-rejected facts' labels)."""
    valid = [f for f in ctx.facts if f.status != "rejected" and f.kind != "class_assertion"]
    if predicted is None:
        predicted = [
            (f.subject_label, f.predicate.removeprefix(prefix), f.object_label) for f in valid
        ]
    exact = {triple_key(t) for t in predicted}
    things = [*ctx.mentions, *ctx.values]
    out: list[str] = []
    for s, r, o in gold:
        rk = _rel_key(r)
        if triple_key((s, r, o)) in exact:
            out.append("correct")
            continue
        if not any(matches(s, m) for m in things):
            out.append("subject_not_found")
            continue
        if not any(matches(o, m) for m in things):
            out.append("object_not_found")
            continue
        pair = [c for c in ctx.relations if matches(s, c.subject) and matches(o, c.object)]
        if not pair:
            out.append("no_candidate_for_pair")
            continue
        if not any(_rel_key(c.predicate.removeprefix(prefix)) == rk for c in pair):
            out.append("candidate_other_relation")
            continue
        kept = any(
            _rel_key(f.predicate.removeprefix(prefix)) == rk
            and matches(s, _label_item(f.subject_label))
            and matches(o, _label_item(f.object_label))
            for f in valid
        )
        out.append("span_or_value_mismatch" if kept else "dropped_after_candidate")
    return out
