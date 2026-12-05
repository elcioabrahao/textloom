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
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import Any, ClassVar

from textloom.languages import all_units, get_pack
from textloom.ontology.labels import property_names
from textloom.ontology.profile import ValueExtractor
from textloom.pipeline.model import Mention, ValueMention
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate

XSD = "http://www.w3.org/2001/XMLSchema#"
_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s+\d+/\d+)?|\d+/\d+"


@dataclass(frozen=True)
class _Patterns:
    """Number/unit and date patterns built from a language pack's unit words and months."""

    number: re.Pattern[str]
    dates: tuple[re.Pattern[str], ...]
    months: dict[str, int]


_PATTERNS: dict[tuple[str, int], _Patterns] = {}


def _patterns(language: str | None) -> _Patterns:
    pack = get_pack(language)
    key = (pack.code, id(pack))
    if key not in _PATTERNS:
        units = "|".join(sorted((re.escape(u) for u in pack.all_units()), key=len, reverse=True))
        months = dict(pack.months)
        dates = [re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")]
        # Year, month, day with CJK markers ("1999年10月1日"), in every language.
        cjk = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
        if months:
            names = "|".join(sorted(months, key=len, reverse=True))
            dates += [
                re.compile(rf"\b(\d{{1,2}})\.?\s+({names})\s+(\d{{4}})\b", re.IGNORECASE),
                re.compile(rf"\b({names})\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE),
            ]
        dates.insert(1, cjk)
        _PATTERNS[key] = _Patterns(
            number=re.compile(rf"(?<![\w.])({_NUM})(?:\s*({units})(?![\w]))?", re.IGNORECASE),
            dates=tuple(dates),
            months=months,
        )
    return _PATTERNS[key]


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


def find_values(
    text: str, offset: int, sentence: int, language: str | None = None
) -> list[ValueMention]:
    """Numbers (with the pack's unit words) and dates (with its month names)."""
    pats = _patterns(language)
    out: list[ValueMention] = []
    taken: list[tuple[int, int]] = []
    for i, pattern in enumerate(pats.dates):
        for m in pattern.finditer(text):
            g = m.groups()
            try:
                if i in (0, 1):  # ISO, or year/month/day with CJK markers
                    d = date(int(g[0]), int(g[1]), int(g[2]))
                elif i == 2:
                    d = date(int(g[2]), pats.months[g[1].lower()], int(g[0]))
                else:
                    d = date(int(g[2]), pats.months[g[0].lower()], int(g[1]))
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
    for m in pats.number.finditer(text):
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


def _is_literal(text: str, language: str | None = None) -> bool:
    pats = _patterns(language)
    t = text.strip()
    if any(p.fullmatch(t) for p in pats.dates):
        return True
    m = pats.number.fullmatch(t)
    return m is not None


def convert(value: ValueMention, target_unit: str | None) -> float | str | None:
    """Value in the property's unit, or None if the units are incompatible."""
    if value.kind != "number":
        return value.value
    target = canonical_unit(target_unit)
    if value.unit is None:
        return float(value.value)
    canon, factor = all_units().get(value.unit, (value.unit, 1.0))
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
            if not (
                m.extractor == "gliner"
                and m.iri is None
                and _is_literal(m.text, ctx.sentence_language(m.sentence))
            )
        ]
        props = ctx.profile.body.values
        ancestors = {c.iri: c.ancestors for c in ctx.profile.body.concepts}
        for sent in ctx.sentences:
            text = ctx.doc.text[sent.start : sent.end]
            values = find_values(text, sent.start, sent.index, sent.language)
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
        # The label's words, and those of each label and alternative label in the sentence's
        # language (ADR 0028); any one of them near the value is a cue.
        cue_sets = [label_words(prop)] + [
            ws
            for name in property_names(prop, ctx.sentence_language(value.sentence))
            if (ws := [w for w in re.split(r"[\s_]+", name.lower()) if w])
        ]
        cue_sets = list({tuple(ws): ws for ws in cue_sets}.values())
        cue = any(_cue_near(ctx.doc.text, value.start, value.end, ws) for ws in cue_sets)
        others = [
            (v.start, v.end)
            for v in ctx.values
            if v.sentence == value.sentence and v.start != value.start
        ]
        distance = min(
            _cue_distance(ctx.doc.text, value.start, value.end, ws, others) for ws in cue_sets
        )
        unit_match = (
            value.unit is not None
            and target is not None
            and (canonical_unit(all_units().get(value.unit, (value.unit, 1.0))[0]) == target)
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
