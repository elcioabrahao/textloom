"""Values: numbers, units and dates bound to datatype properties (FR-EXT-05).

1. Find literals in each sentence: numbers (``18``, ``5.625``, ``1,234``, ``5 5/8``) with an
   optional unit, and dates (ISO, "12 March 2020", "March 12, 2020").
2. Bind a literal to a datatype property when its unit converts to the property's unit
   (inch <-> mm/cm, months, minutes, counts) and/or the property's label words ("ring gauge",
   "length", "academic staff size") occur near it.
3. The subject is the nearest mention in the sentence whose class is in the property's domain
   (with subclasses); failing that, the nearest mention, and validation then rejects the fact
   with the domain rule (FR-VAL-02), which is useful evidence of an ontology gap.
"""

from __future__ import annotations

import re
from datetime import date
from fractions import Fraction
from typing import Any, ClassVar

from textloom.ontology.profile import ValueExtractor
from textloom.pipeline.model import Mention, ValueMention
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate

XSD = "http://www.w3.org/2001/XMLSchema#"
_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s+\d+/\d+)?|\d+/\d+"
_UNITS: dict[str, tuple[str, float]] = {
    # surface -> (canonical unit, factor to canonical)
    "inches": ("inch", 1.0),
    "inch": ("inch", 1.0),
    "in": ("inch", 1.0),
    '"': ("inch", 1.0),
    "″": ("inch", 1.0),
    "polegadas": ("inch", 1.0),
    "polegada": ("inch", 1.0),
    "mm": ("inch", 1 / 25.4),
    "millimetres": ("inch", 1 / 25.4),
    "millimeters": ("inch", 1 / 25.4),
    "milímetros": ("inch", 1 / 25.4),
    "cm": ("inch", 1 / 2.54),
    "centimetres": ("inch", 1 / 2.54),
    "centimeters": ("inch", 1 / 2.54),
    "months": ("month", 1.0),
    "month": ("month", 1.0),
    "meses": ("month", 1.0),
    "mês": ("month", 1.0),
    "years": ("month", 12.0),
    "year": ("month", 12.0),
    "anos": ("month", 12.0),
    "minutes": ("minute", 1.0),
    "minute": ("minute", 1.0),
    "min": ("minute", 1.0),
    "minutos": ("minute", 1.0),
    "hours": ("minute", 60.0),
    "hour": ("minute", 60.0),
    "horas": ("minute", 60.0),
    "cigars": ("cigars", 1.0),
    "charutos": ("cigars", 1.0),
    "percent": ("percent", 1.0),
    "%": ("percent", 1.0),
}
_UNIT_RE = "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True))
_NUMBER = re.compile(rf"(?<![\w.])({_NUM})(?:\s*({_UNIT_RE})(?![\w]))?", re.IGNORECASE)
_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}
_DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})\s+(" + "|".join(_MONTHS) + r")\s+(\d{4})\b", re.IGNORECASE),
    re.compile(r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2}),?\s+(\d{4})\b", re.IGNORECASE),
]


def canonical_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    u = unit.strip().lower()
    if "1/64" in u or "ring" in u:
        return "ring_gauge"
    for key in ("inch", "month", "minute", "cigar", "percent"):
        if key in u:
            return {"cigar": "cigars"}.get(key, key)
    return u


def parse_number(text: str) -> float:
    text = text.replace(",", "").strip()
    parts = text.split()
    total = Fraction(0)
    for p in parts:
        total += Fraction(p)
    return float(total)


def label_words(v: ValueExtractor) -> list[str]:
    raw = v.label.rsplit(".", 1)[-1]
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw).replace("_", " ").lower().split()
    unit = canonical_unit(v.unit)
    if unit in (None, "ring_gauge"):
        return words  # "ringGauge" keeps both words as the cue
    # "lengthInches": the unit word is not a label cue (the unit itself is).
    return [w for w in words if w.removesuffix("es").removesuffix("s") not in unit] or words


def find_values(text: str, offset: int, sentence: int) -> list[ValueMention]:
    out: list[ValueMention] = []
    taken: list[tuple[int, int]] = []
    for pattern in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groups()
            try:
                if pattern is _DATE_PATTERNS[0]:
                    d = date(int(g[0]), int(g[1]), int(g[2]))
                elif pattern is _DATE_PATTERNS[1]:
                    d = date(int(g[2]), _MONTHS[g[1].lower()], int(g[0]))
                else:
                    d = date(int(g[2]), _MONTHS[g[0].lower()], int(g[1]))
            except ValueError:
                continue
            taken.append((m.start(), m.end()))
            out.append(
                ValueMention(
                    start=offset + m.start(),
                    end=offset + m.end(),
                    text=m.group(0),
                    sentence=sentence,
                    value=d.isoformat(),
                    datatype=XSD + "date",
                    unit=None,
                    kind="date",
                )
            )
    for m in _NUMBER.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        try:
            value = parse_number(m.group(1))
        except (ValueError, ZeroDivisionError):
            continue
        unit = m.group(2).lower() if m.group(2) else None
        out.append(
            ValueMention(
                start=offset + m.start(),
                end=offset + m.end(),
                text=m.group(0),
                sentence=sentence,
                value=value,
                datatype=XSD + "decimal",
                unit=unit,
                kind="number",
            )
        )
    return sorted(out, key=lambda v: v.start)


def _is_literal(text: str) -> bool:
    t = text.strip()
    if any(p.fullmatch(t) for p in _DATE_PATTERNS):
        return True
    m = _NUMBER.fullmatch(t)
    return m is not None


def convert(value: ValueMention, target_unit: str | None) -> float | str | None:
    """Value in the property's unit, or None if the units are incompatible."""
    if value.kind != "number":
        return value.value
    target = canonical_unit(target_unit)
    if value.unit is None:
        return float(value.value)
    canon, factor = _UNITS.get(value.unit, (value.unit, 1.0))
    if target is None or target == canon:
        return round(float(value.value) * factor, 6)
    return None


def _cue_near(text: str, start: int, end: int, words: list[str], window: int = 40) -> bool:
    lo, hi = max(0, start - window), min(len(text), end + window)
    near = text[lo:hi].lower()
    hits = sum(1 for w in words if w in near)
    return bool(words) and hits >= max(1, -(-len(words) // 2))


def _cue_distance(
    text: str, start: int, end: int, words: list[str], others: list[tuple[int, int]] | None = None
) -> int:
    """Characters between the value and the nearest cue word. A cue with another value in
    between belongs to that value ("in 1999 and has 300 academic staff")."""
    best = 10**6
    low = text.lower()
    for w in words:
        for m in re.finditer(re.escape(w), low):
            lo, hi = (m.end(), start) if m.end() <= start else (end, m.start())
            if any(lo <= a and b <= hi for a, b in others or []):
                continue
            best = min(best, max(0, hi - lo))
    return best


def _is_year_property(v: ValueExtractor) -> bool:
    dt = (v.datatype or "").removeprefix(XSD)
    return dt in ("gYear", "date") or "year" in v.label.lower()


def _datatype_ok(v: ValueExtractor, value: Any) -> bool:
    dt = (v.datatype or "").removeprefix(XSD)
    if dt in ("integer", "int", "nonNegativeInteger", "positiveInteger", "long"):
        return isinstance(value, float) and value.is_integer()
    if dt in ("decimal", "double", "float"):
        return isinstance(value, float)
    if dt in ("date", "dateTime", "gYear"):
        return isinstance(value, str)
    return True


class ValuesStage:
    name: ClassVar[str] = "values"
    models: ClassVar[tuple[str, ...]] = ()
    inputs: ClassVar[tuple[str, ...]] = ("sentences", "linked_mentions")
    outputs: ClassVar[tuple[str, ...]] = ("values", "datatype_relations")
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        # A zero-shot "entity" whose whole text is a literal ("18 months") is a value, not a
        # name: drop it so the literal can bind to a datatype property.
        ctx.mentions = [
            m
            for m in ctx.mentions
            if not (m.extractor == "gliner" and m.iri is None and _is_literal(m.text))
        ]
        props = ctx.profile.body.values
        ancestors = {c.iri: c.ancestors for c in ctx.profile.body.concepts}
        for sent in ctx.sentences:
            text = ctx.doc.text[sent.start : sent.end]
            values = find_values(text, sent.start, sent.index)
            ctx.values.extend(values)
            mentions = [
                m for m in ctx.mentions if m.sentence == sent.index and (m.iri or m.entity_class)
            ]
            for value in values:
                if any(m.start <= value.start < m.end for m in mentions):
                    continue  # the number is part of a name
                options = [
                    c for prop in props if (c := self._bind(ctx, prop, value, mentions, ancestors))
                ]
                if options:
                    # One literal, one property: the best score, then the closest cue.
                    best = min(options, key=lambda c: (-c[0], c[1], c[2].predicate))
                    ctx.relations.append(best[2])

    def _bind(
        self,
        ctx: Context,
        prop: ValueExtractor,
        value: ValueMention,
        mentions: list[Mention],
        ancestors: dict[str, list[str]],
    ) -> tuple[float, int, RelationCandidate] | None:
        target = canonical_unit(prop.unit)
        words = label_words(prop)
        cue = _cue_near(ctx.doc.text, value.start, value.end, words)
        others = [
            (v.start, v.end)
            for v in ctx.values
            if v.sentence == value.sentence and v.start != value.start
        ]
        distance = _cue_distance(ctx.doc.text, value.start, value.end, words, others)
        unit_match = (
            value.unit is not None
            and target is not None
            and (canonical_unit(_UNITS.get(value.unit, (value.unit, 1.0))[0]) == target)
        )
        if not (cue or unit_match):
            return None
        if value.unit is not None and target is not None and not unit_match:
            return None  # "5 inches" is never a ring gauge, even next to the words
        converted = convert(value, prop.unit) if target != "ring_gauge" else value.value
        if (
            _is_year_property(prop)
            and isinstance(converted, float)
            and converted.is_integer()
            and 1000 <= converted <= 2100
        ):
            converted = str(int(converted))
        if converted is None or not _datatype_ok(prop, converted):
            return None
        domain = set(prop.domain_expanded)
        in_domain = [m for m in mentions if domain and m.types(ancestors) & domain]
        penalty = 0.0
        if not in_domain and domain:
            # FR-EXT-06: look back a few sentences for a subject the domain allows.
            window = int(self.options.get("value_window", 1))
            earlier = [
                m
                for m in ctx.mentions
                if value.sentence - window <= m.sentence < value.sentence
                and (m.iri or m.entity_class)
                and m.types(ancestors) & domain
            ]
            if earlier:
                in_domain, penalty = earlier, 0.15
        pool = in_domain or mentions
        if not pool:
            return None
        subject = min(pool, key=lambda m: (abs(m.start - value.start), m.start))
        score = 0.55 + (0.25 if cue else 0.0) + (0.15 if unit_match else 0.0) - penalty
        bound = value.model_copy(update={"value": converted, "unit": prop.unit})
        return (
            round(score, 4),
            distance,
            RelationCandidate(
                subject=subject,
                predicate=prop.iri,
                object=bound,
                score=round(score, 4),
                extractor="values",
                sentence=value.sentence,
            ),
        )
