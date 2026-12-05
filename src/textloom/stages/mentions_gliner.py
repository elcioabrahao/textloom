"""Zero-shot mentions with GLiNER (FR-EXT-02; model ``gliner-multi``, Apache-2.0).

Labels are the classes that can take part in facts (domain or range of a property), or every
concept when the ontology is small (``gliner_all_concepts_max``, default 60). GLiNER puts all
labels in one prompt, so they go in batches of ``gliner_labels_per_pass`` (default 25). By
default the model sees label names; ``gliner_descriptions: true`` sends "label: definition"
prompts instead (gliner maps each description back to its label name; ADR 0013).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, ClassVar

from textloom.ontology.profile import Profile
from textloom.pipeline.model import Mention, mention_id, trim_span
from textloom.pipeline.runtime import Context, ModelLoader, class_thresholds


def gliner_labels(profile: Profile, all_max: int = 60) -> dict[str, list[str]]:
    """label text -> class IRIs, for the classes GLiNER should look for."""
    by_iri = {c.iri: c for c in profile.body.concepts}
    wanted: set[str] = set()
    for r in profile.body.relations:
        wanted.update(r.domain)
        wanted.update(r.range)
    for v in profile.body.values:
        wanted.update(v.domain)
    if len(by_iri) <= all_max or not wanted:
        wanted = set(by_iri)
    out: dict[str, set[str]] = defaultdict(set)
    for iri in sorted(wanted):
        c = by_iri.get(iri)
        if c is not None and c.pref_label:
            out[c.pref_label.strip()].add(iri)
    return {k: sorted(v) for k, v in sorted(out.items())}


def load_gliner(loader: ModelLoader, key: str) -> Any:
    def factory(entry: Any, cache: str) -> Any:
        from gliner import GLiNER

        model = GLiNER.from_pretrained(  # pyright: ignore[reportUnknownMemberType]
            entry.hub_id, revision=entry.revision, cache_dir=cache
        )
        if loader.device != "cpu":
            model = model.to(loader.device)
        model.eval()
        return model

    return loader.get(key, factory)


class GlinerMentionsStage:
    name: ClassVar[str] = "mentions_gliner"
    models: ClassVar[tuple[str, ...]] = ("gliner-multi", "mdeberta-v3-base")
    inputs: ClassVar[tuple[str, ...]] = ("sentences", "profile")
    outputs: ClassVar[tuple[str, ...]] = ("mentions",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        labels = gliner_labels(ctx.profile, int(self.options.get("gliner_all_concepts_max", 60)))
        if not labels or not ctx.sentences:
            return
        model = load_gliner(self.loader, "gliner-multi")
        per_pass = int(self.options.get("gliner_labels_per_pass", 25))
        threshold = ctx.threshold("mention", 0.5)
        # Query at the lowest per-class threshold, then filter per class (FR-ONT-05).
        overrides = class_thresholds(ctx.profile)
        threshold = min([threshold, *overrides.values()])
        use_desc = bool(self.options.get("gliner_descriptions", False))
        definitions = {c.pref_label: c.definition for c in ctx.profile.body.concepts}
        names = list(labels)
        texts = [ctx.doc.text[s.start : s.end] for s in ctx.sentences]
        found: dict[tuple[int, int, str], float] = {}
        for i in range(0, len(names), per_pass):
            chunk = names[i : i + per_pass]
            prompt: Any = chunk
            if use_desc:
                prompt = {n: f"{n}: {definitions.get(n) or n}"[:200] for n in chunk}
            results = model.inference(
                texts=texts, labels=prompt, flat_ner=True, threshold=threshold, batch_size=8
            )
            for sent, ents in zip(ctx.sentences, results, strict=True):
                for e in ents:
                    key = (sent.start + int(e["start"]), sent.start + int(e["end"]), e["label"])
                    found[key] = max(found.get(key, 0.0), float(e["score"]))
        # One label per span: the best-scoring one (flat NER across label batches).
        best: dict[tuple[int, int], tuple[str, float]] = {}
        for (start, end, label), score in found.items():
            if (start, end) not in best or score > best[(start, end)][1]:
                best[(start, end)] = (label, score)
        for (raw_start, raw_end), (label, score) in sorted(best.items()):
            start, end = trim_span(ctx.doc.text, raw_start, raw_end)
            if start >= end:
                continue
            sent = ctx.sentence_of(start)
            for iri in labels.get(label, [])[:1]:
                if not ctx.keeps(iri, score):
                    continue
                ctx.mentions.append(
                    Mention(
                        id=mention_id(ctx.doc.sha256, start, end, "gliner"),
                        start=start,
                        end=end,
                        text=ctx.doc.text[start:end],
                        sentence=sent.index if sent else 0,
                        page=sent.page if sent else None,
                        extractor="gliner",
                        score=round(score, 6),
                        entity_class=iri,
                    )
                )
