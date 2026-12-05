"""Optional LLM adjudication of relations (FR-EXT-08, NFR-SEC-05; ADR 0015, ADR 0024).

Two kinds of question, each "which of these options does the passage state, or none":

- **Low candidates** (always): for each (subject, object) pair whose best candidate scores
  below ``adjudicate_below`` (default 0.7), the options are the properties the extractors
  proposed for that pair. A chosen one is kept with score ``max(score, adjudicate_below)``
  and extractor ``llm``; the others are dropped.
- **Typed pairs** (``adjudicate_pairs: typed``, ADR 0024): pairs of mentions in a sentence
  that no extractor linked. The options are the ontology's properties whose domain and range
  fit the pair's types, in either direction (in ``domain_range: soft`` mode, those where at
  least one side fits), and datatype properties whose domain fits the entity and whose
  datatype fits the value. A chosen one becomes a candidate below ``review_below``, so its fact
  goes to review: the model alone never makes a fact ``valid``. At most
  ``adjudicate_max_pairs`` (default 20) pairs per sentence are asked.

The model cannot invent a property or an entity. Document text travels only in the passage,
where the two entities are marked ``[[A]]``...``[[/A]]`` and ``[[B]]``...``[[/B]]``; the
question and options carry ontology labels only (NFR-SEC-05). Token cost goes to the job
report; facts supported by a chosen candidate are labelled ``ai_adjudicated``.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, ClassVar

from textloom.pipeline.model import Mention, ValueMention
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate, domain_range_mode

QUESTION = (
    "Which relation does the passage state between the entity marked [[A]] and the one "
    "marked [[B]]? Answer with the option index, or -1 if none."
)
_DATE_TYPES = ("#date", "#dateTime", "#gYear", "#gYearMonth")
_NUMBER_TYPES = ("integer", "int", "long", "nonNegativeInteger", "decimal", "double", "float")

Arg = Mention | ValueMention


def _mark(ctx: Context, sentence: int, a: Arg, b: Arg) -> str:
    sent = next((s for s in ctx.sentences if s.index == sentence), None)
    if sent is None:
        return ""
    text = ctx.doc.text
    marks = sorted(
        [(a.start, "[[A]]"), (a.end, "[[/A]]"), (b.start, "[[B]]"), (b.end, "[[/B]]")],
        key=lambda x: (x[0], x[1].startswith("[[/") is False),
    )
    out: list[str] = []
    pos = sent.start
    for offset, tag in marks:
        offset = min(max(offset, sent.start), sent.end)
        out.append(text[pos:offset])
        out.append(tag)
        pos = offset
    out.append(text[pos : sent.end])
    return "".join(out)


def _value_fits(value: ValueMention, datatype: str | None) -> bool:
    if not datatype:
        return True
    if datatype.endswith(_DATE_TYPES):
        if value.kind == "date":
            return True
        number = value.value if isinstance(value.value, int | float) else None
        return number is not None and float(number).is_integer() and 1000 <= number <= 2999
    if datatype.endswith(_NUMBER_TYPES):
        return value.kind == "number"
    return True


class AdjudicatorStage:
    name: ClassVar[str] = "adjudicator"
    models: ClassVar[tuple[str, ...]] = ()
    inputs: ClassVar[tuple[str, ...]] = ("relations",)
    outputs: ClassVar[tuple[str, ...]] = ("relations",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options
        self._provider: Any = options.get("provider")
        self.typed = options.get("adjudicate_pairs", "candidates") == "typed"
        self.soft = domain_range_mode(options) == "soft"
        self.max_pairs = int(options.get("adjudicate_max_pairs", 20))
        self._used = False

    def _llm(self) -> Any:
        if self._provider is None:
            import os

            from textloom.llm import get_provider

            self._provider = get_provider(os.environ.get("TEXTLOOM_ADJUDICATOR_PROVIDER"))
        self._used = True
        return self._provider

    def _ask(self, ctx: Context, sentence: int, a: Arg, b: Arg, options: list[str]) -> int:
        return int(self._llm().choose(_mark(ctx, sentence, a, b), QUESTION, options))

    def run(self, ctx: Context) -> None:
        labels = {r.iri: r.label for r in ctx.profile.body.relations}
        labels.update({v.iri: v.label for v in ctx.profile.body.values})
        below = ctx.threshold("adjudicate_below", 0.7)
        groups: dict[tuple[str, int, int], list[RelationCandidate]] = defaultdict(list)
        for rc in ctx.relations:
            groups[(rc.subject.id, rc.object.start, rc.object.end)].append(rc)
        kept: list[RelationCandidate] = []
        for _key, cands in sorted(groups.items()):
            if max(c.score for c in cands) >= below:
                kept.extend(cands)
                continue
            props = sorted({c.predicate for c in cands})
            first = cands[0]
            options = [f"{labels.get(p, p)} (A → B)" for p in props]
            choice = self._ask(ctx, first.sentence, first.subject, first.object, options)
            if not 0 <= choice < len(props):
                continue
            best = max((c for c in cands if c.predicate == props[choice]), key=lambda c: c.score)
            kept.append(
                RelationCandidate(
                    subject=best.subject,
                    predicate=best.predicate,
                    object=best.object,
                    score=max(best.score, below),
                    extractor="llm",
                    sentence=best.sentence,
                )
            )
        if self.typed:
            kept.extend(self._typed_pairs(ctx, labels, set(groups)))
        ctx.relations = kept
        if self._used and self._provider is not None:
            usage = self._provider.usage
            ctx.llm_tokens = {
                "input": usage.input_tokens,
                "output": usage.output_tokens,
                "calls": usage.calls,
            }

    # ---------------------------------------------------------------- typed pairs (ADR 0024)

    def _fits(self, types: set[str], domain: list[str], range_: list[str], other: set[str]) -> bool:
        dom_ok = not domain or bool(types & set(domain))
        rng_ok = not range_ or bool(other & set(range_))
        return (dom_ok or rng_ok) if self.soft else (dom_ok and rng_ok)

    def _typed_pairs(
        self, ctx: Context, labels: dict[str, str], seen: set[tuple[str, int, int]]
    ) -> list[RelationCandidate]:
        ancestors = {c.iri: c.ancestors for c in ctx.profile.body.concepts}
        rels = ctx.profile.body.relations
        vals = ctx.profile.body.values
        score = round(ctx.threshold("review_below", 0.7) * 0.9, 4)
        out: list[RelationCandidate] = []
        for sent in ctx.sentences:
            ents = sorted(
                (m for m in ctx.mentions if m.sentence == sent.index and (m.iri or m.entity_class)),
                key=lambda m: (m.start, m.end),
            )
            values = sorted(
                (v for v in ctx.values if v.sentence == sent.index), key=lambda v: v.start
            )
            asked = 0
            for i, a in enumerate(ents):
                for b in ents[i + 1 :]:
                    if asked >= self.max_pairs:
                        break
                    if (a.id, b.start, b.end) in seen or (b.id, a.start, a.end) in seen:
                        continue
                    if a.start < b.end and b.start < a.end:
                        continue  # overlapping spans are one entity read twice
                    ta, tb = a.types(ancestors), b.types(ancestors)
                    options: list[tuple[str, Mention, Mention, str]] = []
                    for r in rels:
                        if self._fits(ta, r.domain_expanded, r.range_expanded, tb):
                            options.append((r.iri, a, b, f"{labels[r.iri]} (A → B)"))
                        if self._fits(tb, r.domain_expanded, r.range_expanded, ta):
                            options.append((r.iri, b, a, f"{labels[r.iri]} (B → A)"))
                    if not options:
                        continue
                    asked += 1
                    choice = self._ask(ctx, sent.index, a, b, [o[3] for o in options])
                    if 0 <= choice < len(options):
                        prop, subj, obj, _label = options[choice]
                        out.append(
                            RelationCandidate(
                                subject=subj,
                                predicate=prop,
                                object=obj,
                                score=score,
                                extractor="llm",
                                sentence=sent.index,
                            )
                        )
            for a in ents:
                for v in values:
                    if asked >= self.max_pairs:
                        break
                    if (a.id, v.start, v.end) in seen or (a.start < v.end and v.start < a.end):
                        continue
                    ta = a.types(ancestors)
                    vopts = [
                        (p.iri, f"{labels[p.iri]} (A → B)")
                        for p in vals
                        if (not p.domain_expanded or ta & set(p.domain_expanded) or self.soft)
                        and _value_fits(v, p.datatype)
                    ]
                    if not vopts:
                        continue
                    asked += 1
                    choice = self._ask(ctx, sent.index, a, v, [o[1] for o in vopts])
                    if 0 <= choice < len(vopts):
                        out.append(
                            RelationCandidate(
                                subject=a,
                                predicate=vopts[choice][0],
                                object=v,
                                score=score,
                                extractor="llm",
                                sentence=sent.index,
                            )
                        )
        return out
