"""Error analysis by relation type (FR-EVAL-03; v1 success criterion fallback; M3 item 1).

Counts follow the Text2KGBench metric (``metrics.score_sentence``): triples are compared by
their normalised key; in each sentence, predictions whose relation is not a gold relation of
that sentence are ignored by the metric. Here they are kept as ``unscored`` so they stay
visible, but they never lower precision.

Every gold triple a system misses gets one error class, in this order of precedence:

- ``wrong_relation``: a prediction has the same subject and object, another relation
  (counted in ``confusion`` as gold relation -> predicted relation);
- ``inverted``: a prediction has the same relation with subject and object swapped;
- ``object_boundary`` / ``object_value``: same subject and relation, another object; boundary
  when one normalised object contains the other, value otherwise (e.g. date or number form);
- ``subject_boundary`` / ``subject_value``: the same for the subject;
- ``missed``: nothing close was predicted.

Relations are aggregated by label across ontologies (``country`` in several ontologies is
one row). Everything here is a pure function of gold sentences and predictions.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from textloom.evaluation.metrics import Triple, norm_part
from textloom.evaluation.text2kgbench import LITERAL_RANGES, Item

ERROR_CLASSES = (
    "missed",
    "wrong_relation",
    "inverted",
    "subject_boundary",
    "subject_value",
    "object_boundary",
    "object_value",
)
SAMPLES_PER_RELATION = 3


def _prf(correct: int, predicted: int, gold: int) -> tuple[float, float, float]:
    p = correct / predicted if predicted else 0.0
    r = correct / gold if gold else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 4), round(r, 4), round(f1, 4)


@dataclass
class Counts:
    gold: int = 0
    predicted: int = 0
    correct: int = 0

    @property
    def p(self) -> float:
        return _prf(self.correct, self.predicted, self.gold)[0]

    @property
    def r(self) -> float:
        return _prf(self.correct, self.predicted, self.gold)[1]

    @property
    def f1(self) -> float:
        return _prf(self.correct, self.predicted, self.gold)[2]


@dataclass
class RelationStats(Counts):
    relation: str = ""
    kind: str = "object"  # object | datatype
    unscored: int = 0
    misses: Counter[str] = field(default_factory=Counter[str])

    def as_dict(self) -> dict[str, Any]:
        return {
            "relation": self.relation,
            "kind": self.kind,
            "gold": self.gold,
            "predicted": self.predicted,
            "correct": self.correct,
            "unscored": self.unscored,
            "p": self.p,
            "r": self.r,
            "f1": self.f1,
            "misses": dict(sorted(self.misses.items())),
        }


@dataclass
class Analysis:
    relations: list[RelationStats]
    by_kind: dict[str, Counts]
    misses: Counter[str]
    confusion: Counter[tuple[str, str]]
    samples: dict[str, list[dict[str, Any]]]

    def as_dict(self) -> dict[str, Any]:
        return {
            "relations": [r.as_dict() for r in self.relations],
            "by_kind": {
                k: {"gold": c.gold, "predicted": c.predicted, "correct": c.correct, "f1": c.f1}
                for k, c in sorted(self.by_kind.items())
            },
            "misses": dict(sorted(self.misses.items())),
            "confusion": [
                {"gold": g, "predicted": p, "count": n}
                for (g, p), n in sorted(self.confusion.items(), key=lambda x: (-x[1], x[0]))
            ],
            "samples": self.samples,
        }


def _rel(label: str) -> str:
    return label.replace("_", " ").strip()


def relation_kinds(items: Iterable[Item]) -> dict[str, str]:
    """Relation label (spaces, not underscores) -> ``object`` or ``datatype``."""
    kinds: dict[str, str] = {}
    for item in items:
        for r in item.ontology.relations:
            literal = (r.get("range") or "").strip().lower() in LITERAL_RANGES
            kinds.setdefault(_rel(r["label"]), "datatype" if literal else "object")
    return kinds


def _part_error(gold: str, pred: str, part: str) -> str:
    g, p = norm_part(gold), norm_part(pred)
    return f"{part}_boundary" if g and p and (g in p or p in g) else f"{part}_value"


def classify_miss(gold: Triple, system: Sequence[Triple]) -> tuple[str, str | None]:
    """Error class of a missed gold triple and, for ``wrong_relation``, the relation used."""
    gs, gr, go = norm_part(gold[0]), _rel(gold[1]), norm_part(gold[2])
    norm = [(norm_part(s), _rel(r), norm_part(o), (s, r, o)) for s, r, o in system]
    for s, r, o, _t in norm:
        if s == gs and o == go and r != gr:
            return "wrong_relation", r
    for s, r, o, _t in norm:
        if s == go and o == gs and r == gr:
            return "inverted", None
    for s, r, _o, t in norm:
        if s == gs and r == gr:
            return _part_error(gold[2], t[2], "object"), None
    for _s, r, o, t in norm:
        if o == go and r == gr:
            return _part_error(gold[0], t[0], "subject"), None
    return "missed", None


def _key(t: Triple) -> tuple[str, str, str]:
    return (norm_part(t[0]), norm_part(_rel(t[1])), norm_part(t[2]))


def analyse(items: Sequence[Item], predictions: Mapping[str, Sequence[Triple]]) -> Analysis:
    kinds = relation_kinds(items)
    stats: dict[str, RelationStats] = {}

    def row(rel: str) -> RelationStats:
        if rel not in stats:
            stats[rel] = RelationStats(relation=rel, kind=kinds.get(rel, "object"))
        return stats[rel]

    misses: Counter[str] = Counter()
    confusion: Counter[tuple[str, str]] = Counter()
    samples: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        for sent in item.sentences:
            system = list(predictions.get(sent.id, []))
            gold_by_key = {_key(g): g for g in sent.triples}
            gold_rels = {_rel(g[1]) for g in sent.triples}
            pred_by_key: dict[tuple[str, str, str], Triple] = {}
            for t in system:
                pred_by_key.setdefault(_key(t), t)
            for k, t in pred_by_key.items():
                rel = _rel(t[1])
                if rel in gold_rels:
                    row(rel).predicted += 1
                    row(rel).correct += k in gold_by_key
                else:
                    row(rel).unscored += 1
            for k, g in gold_by_key.items():
                stat = row(_rel(g[1]))
                stat.gold += 1
                if k in pred_by_key:
                    continue
                error, used = classify_miss(g, system)
                stat.misses[error] += 1
                misses[error] += 1
                if used is not None:
                    confusion[(stat.relation, used)] += 1
                bucket = samples.setdefault(stat.relation, [])
                if len(bucket) < SAMPLES_PER_RELATION:
                    bucket.append(
                        {
                            "sentence": sent.id,
                            "text": sent.text,
                            "gold": list(g),
                            "error": error,
                            "predicted": [list(t) for t in system],
                        }
                    )
    by_kind: dict[str, Counts] = {}
    for s in stats.values():
        c = by_kind.setdefault(s.kind, Counts())
        c.gold += s.gold
        c.predicted += s.predicted
        c.correct += s.correct
    relations = sorted(stats.values(), key=lambda s: (-s.gold, s.relation))
    return Analysis(relations, by_kind, misses, confusion, samples)


# --------------------------------------------------------------------------- report


def _quote(text: str, limit: int = 160) -> str:
    text = " ".join(text.split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _main_error(stat: RelationStats) -> str:
    if not stat.misses:
        return "—"
    error, n = sorted(stat.misses.items(), key=lambda x: (-x[1], x[0]))[0]
    return f"{error} ({n})"


def analysis_markdown(
    analyses: Mapping[str, Analysis], focus: str = "hybrid", top: int = 20, samples: bool = False
) -> str:
    """The per-relation report: totals by property kind and error class for every system,
    then where ``focus`` loses against the best other system, relation by relation.
    ``samples`` adds error examples, which quote benchmark sentences: keep them out of
    committed reports when the benchmark data may not be redistributed (ADR 0012)."""
    systems = list(analyses)
    lines = [
        "## Errors by relation type",
        "",
        "Counts follow the Text2KGBench metric (micro-averaged here, so they differ from the "
        "per-ontology means above). Relations are grouped by label across ontologies.",
        "",
        "### Totals by property kind",
        "",
        "| System | Kind | Gold | Predicted | Correct | P | R | F1 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in systems:
        for kind, c in sorted(analyses[name].by_kind.items()):
            lines.append(
                f"| {name} | {kind} | {c.gold} | {c.predicted} | {c.correct} | "
                f"{c.p:.3f} | {c.r:.3f} | {c.f1:.3f} |"
            )
    lines += [
        "",
        "### Why gold triples are missed",
        "",
        "| System | " + " | ".join(ERROR_CLASSES) + " |",
        "| --- | " + " | ".join("---" for _ in ERROR_CLASSES) + " |",
    ]
    for name in systems:
        m = analyses[name].misses
        lines.append(f"| {name} | " + " | ".join(str(m.get(e, 0)) for e in ERROR_CLASSES) + " |")
    if focus not in analyses:
        return "\n".join(lines) + "\n"
    mine = {s.relation: s for s in analyses[focus].relations}
    others = [n for n in systems if n != focus]
    rows: list[tuple[int, str, RelationStats, RelationStats | None, str]] = []
    for rel, s in mine.items():
        best: RelationStats | None = None
        best_name = ""
        for n in others:
            o = next((x for x in analyses[n].relations if x.relation == rel), None)
            if o is not None and (best is None or o.correct > best.correct):
                best, best_name = o, n
        lost = (best.correct if best else 0) - s.correct
        if lost > 0:
            rows.append((lost, rel, s, best, best_name))
    rows.sort(key=lambda x: (-x[0], x[1]))
    lines += [
        "",
        f"## Where `{focus}` loses",
        "",
        f"Relations where another system finds more gold triples than `{focus}`, by triples "
        f"lost. {len(rows)} relation(s); the top {min(top, len(rows))} are shown.",
        "",
        f"| Relation | Kind | Gold | {focus} correct | Best other | Lost | {focus} F1 | "
        "Best F1 | Main error |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for lost, rel, s, best, best_name in rows[:top]:
        assert best is not None
        lines.append(
            f"| {rel} | {s.kind} | {s.gold} | {s.correct} | {best.correct} ({best_name}) | "
            f"{lost} | {s.f1:.3f} | {best.f1:.3f} | {_main_error(s)} |"
        )
    conf = sorted(analyses[focus].confusion.items(), key=lambda x: (-x[1], x[0]))[:top]
    lines += [
        "",
        f"### Most confused relations (`{focus}`)",
        "",
        "| Gold relation | Predicted instead | Count |",
        "| --- | --- | --- |",
    ]
    lines += [f"| {g} | {p} | {n} |" for (g, p), n in conf] or ["| — | — | 0 |"]
    if not samples:
        return "\n".join(lines) + "\n"
    lines += ["", f"### Sample errors (`{focus}`, top relations above)", ""]
    for _lost, rel, _s, _b, _n in rows[: min(top, 10)]:
        for ex in analyses[focus].samples.get(rel, []):
            pred = "; ".join(f"({', '.join(t)})" for t in ex["predicted"]) or "nothing"
            lines.append(
                f'- `{rel}` · {ex["error"]} · {ex["sentence"]}: "{_quote(ex["text"])}" — '
                f"gold ({', '.join(ex['gold'])}); predicted {_quote(pred, 200)}"
            )
    return "\n".join(lines) + "\n"
