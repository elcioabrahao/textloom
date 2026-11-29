"""Optional LLM adjudication of low-confidence relations (FR-EXT-08, NFR-SEC-05).

For each (subject, object) pair whose best relation candidate scores below
``adjudicate_below`` (default 0.7), the LLM chooses among the candidate properties the
extractors proposed for that pair, or none. It cannot invent a property or an entity. A chosen
candidate is kept with score ``max(score, adjudicate_below)`` and extractor ``llm``; facts it
supports are labelled ``ai_adjudicated``. Rejected options are dropped. Token cost goes to the
job report.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, ClassVar

from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate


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

    def _llm(self) -> Any:
        if self._provider is None:
            import os

            from textloom.llm import get_provider

            self._provider = get_provider(os.environ.get("TEXTLOOM_ADJUDICATOR_PROVIDER"))
        return self._provider

    def run(self, ctx: Context) -> None:
        below = ctx.threshold("adjudicate_below", 0.7)
        labels = {r.iri: r.label for r in ctx.profile.body.relations}
        labels.update({v.iri: v.label for v in ctx.profile.body.values})
        groups: dict[tuple[str, int, int], list[RelationCandidate]] = defaultdict(list)
        for rc in ctx.relations:
            groups[(rc.subject.id, rc.object.start, rc.object.end)].append(rc)
        kept: list[RelationCandidate] = []
        provider = None
        for _key, cands in sorted(groups.items()):
            if max(c.score for c in cands) >= below:
                kept.extend(cands)
                continue
            provider = provider or self._llm()
            options = sorted({c.predicate for c in cands})
            subj = cands[0].subject.text
            chosen: str
            obj = cands[0].object.text
            sent = next((s for s in ctx.sentences if s.index == cands[0].sentence), None)
            passage = ctx.doc.text[sent.start : sent.end] if sent else ""
            question = (
                f'Which relation does the passage state from "{subj}" to "{obj}"? '
                "Answer with the option index, or -1 if none."
            )
            choice = int(provider.choose(passage, question, [labels.get(o, o) for o in options]))
            if choice < 0:
                continue
            chosen = options[choice]
            best = max((c for c in cands if c.predicate == chosen), key=lambda c: c.score)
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
        ctx.relations = kept
        if provider is not None:
            ctx.llm_tokens = {
                "input": provider.usage.input_tokens,
                "output": provider.usage.output_tokens,
                "calls": provider.usage.calls,
            }
