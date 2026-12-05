"""Lexical mentions compiled from the profile (FR-EXT-02, FR-ONT-02 a).

spaCy ``PhraseMatcher`` on three attributes:

- ``LOWER`` for ordinary labels and their compiled variants;
- ``ORTH`` for case-sensitive labels (short labels, acronyms; ADR 0007);
- ``LEMMA`` when the pipeline has a lemmatizer, so "fermented leaves" also matches labels in
  their base form. Lemma-only matches score lower than exact matches.

Text in a language is matched with the labels in that language and the untagged ones; a
concept without a label in that language keeps all its labels (FR-ONT-06, ADR 0028). Each text
unit uses the matchers of its own language.

Overlapping matches keep the longest span. A span owned by several concepts is kept with all
of them and flagged as a disagreement (an ambiguity for review, never a silent choice).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, ClassVar

from textloom.ontology.labels import patterns_for
from textloom.pipeline.model import Mention, mention_id
from textloom.pipeline.runtime import Context, ModelLoader
from textloom.stages.linguistic import load_nlp


class _Compiled:
    def __init__(self, nlp: Any, ctx: Context, language: str) -> None:
        from spacy.matcher import PhraseMatcher

        self.lower = PhraseMatcher(nlp.vocab, attr="LOWER")
        self.orth = PhraseMatcher(nlp.vocab, attr="ORTH")
        self.lemma = PhraseMatcher(nlp.vocab, attr="LEMMA") if nlp.has_pipe("lemmatizer") else None
        self.owners: dict[str, set[str]] = defaultdict(set)
        lower: dict[str, set[str]] = defaultdict(set)
        orth: dict[str, set[str]] = defaultdict(set)
        lemma_src: dict[str, set[str]] = defaultdict(set)
        for concept in ctx.profile.body.concepts:
            for p in patterns_for(concept, language):
                if p.case_sensitive:
                    orth[p.text].add(concept.iri)
                else:
                    lower[p.lower].add(concept.iri)
                    if p.kind != "variant":
                        lemma_src[p.text].add(concept.iri)
        for key, iris in sorted(lower.items()):
            self.lower.add(f"L|{key}", [nlp.make_doc(key)])
            self.owners[f"L|{key}"] |= iris
        for key, iris in sorted(orth.items()):
            self.orth.add(f"O|{key}", [nlp.make_doc(key)])
            self.owners[f"O|{key}"] |= iris
        if self.lemma is not None:
            texts = sorted(lemma_src)
            for text, pdoc in zip(texts, nlp.pipe(texts), strict=True):
                lemma_key = " ".join(t.lemma_.lower() for t in pdoc)
                self.lemma.add(f"M|{lemma_key}", [pdoc])
                self.owners[f"M|{lemma_key}"] |= lemma_src[text]


class LexicalMentionsStage:
    name: ClassVar[str] = "mentions_lexical"
    models: ClassVar[tuple[str, ...]] = ()
    inputs: ClassVar[tuple[str, ...]] = ("tokens", "profile")
    outputs: ClassVar[tuple[str, ...]] = ("mentions",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options
        self._compiled: dict[tuple[str, str], _Compiled] = {}

    def _matchers(self, ctx: Context, language: str) -> _Compiled:
        key = (ctx.profile.profile_hash, language)
        if key not in self._compiled:
            self._compiled[key] = _Compiled(load_nlp(self.loader, language), ctx, language)
        return self._compiled[key]

    def run(self, ctx: Context) -> None:
        from spacy.util import filter_spans

        for unit in ctx.doc.units:
            sdoc = ctx.spacy_docs.get(unit.index)
            if sdoc is None:
                continue
            m = self._matchers(ctx, ctx.unit_language(unit.index))
            spans: list[Any] = []
            kinds: dict[tuple[int, int], set[str]] = defaultdict(set)
            owners: dict[tuple[int, int], set[str]] = defaultdict(set)
            exact_owners: dict[tuple[int, int], set[str]] = defaultdict(set)
            matchers = [m.lower, m.orth] + ([m.lemma] if m.lemma is not None else [])
            for matcher in matchers:
                for match_id, start, end in matcher(sdoc):
                    label = sdoc.vocab.strings[match_id]
                    span = sdoc[start:end]
                    spans.append(span)
                    kinds[(start, end)].add(label[0])
                    owners[(start, end)] |= m.owners[label]
                    if label[0] in "LO":
                        exact_owners[(start, end)] |= m.owners[label]
            for span in sorted(filter_spans(spans), key=lambda s: s.start_char):
                k = (span.start, span.end)
                # An exact match beats a lemma match on the same span ("Vitolas" is the
                # label of Vitolas, even though its lemma is "vitola").
                lemma_only = kinds[k] == {"M"}
                score = 0.9 if lemma_only else 1.0
                concepts = [c for c in sorted(exact_owners[k] or owners[k]) if ctx.keeps(c, score)]
                if not concepts:
                    continue  # every candidate class asks for a higher score (FR-ONT-05)
                start, end = unit.start + span.start_char, unit.start + span.end_char
                sent = ctx.sentence_of(start)
                extractor = "lexical_lemma" if lemma_only else "lexical"
                ctx.mentions.append(
                    Mention(
                        id=mention_id(ctx.doc.sha256, start, end, extractor),
                        start=start,
                        end=end,
                        text=ctx.doc.text[start:end],
                        sentence=sent.index if sent else 0,
                        page=unit.page,
                        extractor=extractor,
                        score=score,
                        concepts=concepts,
                        disagreement=len(concepts) > 1,
                    )
                )
