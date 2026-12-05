"""Linking: resolve mentions to concept IRIs (FR-EXT-03, FR-EXT-07).

Order: exact label, lemma, string similarity (rapidfuzz), embedding similarity (labels +
definitions, ``minilm-multilingual``). A typed GLiNER mention links only to its class or a
concept below it; otherwise it stays an entity mention of that class (an individual).

Overlapping mentions from different extractors are merged: agreement raises confidence
(noisy-or); disagreement keeps the lexical reading, records the other as an alternative and
flags the mention for review.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, ClassVar

from textloom.languages import articles_pattern
from textloom.ontology.profile import Profile
from textloom.pipeline.model import Mention
from textloom.pipeline.runtime import Context, ModelLoader
from textloom.stages.linguistic import load_nlp


def normalise_surface(text: str) -> str:
    return re.sub(r"\s+", " ", articles_pattern().sub("", text.strip())).lower()


def noisy_or(*scores: float) -> float:
    p = 1.0
    for s in scores:
        p *= 1.0 - max(0.0, min(1.0, s))
    return round(1.0 - p, 6)


class _Index:
    def __init__(self, profile: Profile) -> None:
        self.label_owner: dict[str, set[str]] = defaultdict(set)
        self.descendants: dict[str, set[str]] = defaultdict(set)
        self.ancestors = {c.iri: c.ancestors for c in profile.body.concepts}
        self.labels: list[tuple[str, str]] = []  # (normalised label, iri)
        for c in profile.body.concepts:
            for p in c.patterns:
                if p.kind != "variant":
                    self.label_owner[normalise_surface(p.text)].add(c.iri)
                    self.labels.append((normalise_surface(p.text), c.iri))
            for a in c.ancestors:
                self.descendants[a].add(c.iri)
        self.labels.sort()
        self.definitions = {
            c.iri: f"{c.pref_label or ''}: {c.definition or ''}" for c in profile.body.concepts
        }

    def allowed(self, cls: str) -> set[str]:
        return {cls} | self.descendants.get(cls, set())


class LinkingStage:
    name: ClassVar[str] = "linking"
    models: ClassVar[tuple[str, ...]] = ()
    optional_models: ClassVar[tuple[str, ...]] = ("minilm-multilingual",)
    inputs: ClassVar[tuple[str, ...]] = ("mentions",)
    outputs: ClassVar[tuple[str, ...]] = ("linked_mentions",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options
        self._index: dict[str, _Index] = {}
        self._emb: dict[str, Any] = {}

    def _idx(self, profile: Profile) -> _Index:
        if profile.profile_hash not in self._index:
            self._index[profile.profile_hash] = _Index(profile)
        return self._index[profile.profile_hash]

    def run(self, ctx: Context) -> None:
        idx = self._idx(ctx.profile)
        ctx.mentions = self._merge(ctx.mentions, idx)
        lemma_of = self._lemmatiser(ctx)
        for m in ctx.mentions:
            if m.concepts:
                m.iri = m.concepts[0]
                m.link_method = "lemma" if m.extractor == "lexical_lemma" else "exact"
                m.link_score = m.score
                continue
            if m.entity_class is None:
                continue
            self._link_typed(m, idx, ctx, lemma_of)

    # ---------------------------------------------------------------- merge

    def _merge(self, mentions: list[Mention], idx: _Index) -> list[Mention]:
        lexical = [m for m in mentions if m.extractor.startswith("lexical")]
        others = [m for m in mentions if not m.extractor.startswith("lexical")]
        kept: list[Mention] = list(lexical)
        for g in others:
            overlap = [lx for lx in lexical if lx.start < g.end and g.start < lx.end]
            if not overlap:
                kept.append(g)
                continue
            for lx in overlap:
                types: set[str] = set()
                for c in lx.concepts:
                    types |= {c, *idx.ancestors.get(c, [])}
                if g.entity_class in types:
                    lx.agreeing = sorted({*lx.agreeing, g.extractor})
                    lx.score = noisy_or(lx.score, g.score)
                else:
                    lx.alternatives = sorted({*lx.alternatives, f"{g.extractor}:{g.entity_class}"})
                    lx.disagreement = True
        return sorted(kept, key=lambda m: (m.start, m.end, m.extractor))

    # ---------------------------------------------------------------- typed mentions

    def _lemmatiser(self, ctx: Context) -> Any:
        """Lemmas with the pipeline of the mention's language (ADR 0028)."""
        pipes: dict[str, Any] = {}

        def lemma(text: str, language: str) -> str:
            if language not in pipes:
                pipes[language] = load_nlp(self.loader, language)
            nlp = pipes[language]
            if not nlp.has_pipe("lemmatizer"):
                return normalise_surface(text)
            return normalise_surface(" ".join(t.lemma_ for t in nlp(text)))

        return lemma

    def _link_typed(self, m: Mention, idx: _Index, ctx: Context, lemma_of: Any) -> None:
        assert m.entity_class is not None
        allowed = idx.allowed(m.entity_class)
        surface = normalise_surface(m.text)
        exact = sorted(idx.label_owner.get(surface, set()) & allowed)
        if exact:
            m.iri, m.link_method, m.link_score = exact[0], "exact", 1.0
            return
        lemma = lemma_of(m.text, ctx.sentence_language(m.sentence))
        by_lemma = sorted(idx.label_owner.get(lemma, set()) & allowed)
        if by_lemma:
            m.iri, m.link_method, m.link_score = by_lemma[0], "lemma", 0.95
            return
        threshold = ctx.threshold("link", 0.75)
        candidates = [(lab, iri) for lab, iri in idx.labels if iri in allowed]
        if not candidates:
            return
        from rapidfuzz import fuzz

        scored = sorted(
            ((fuzz.ratio(surface, lab) / 100.0, iri) for lab, iri in candidates),
            key=lambda x: (-x[0], x[1]),
        )
        if scored and scored[0][0] >= max(threshold, 0.9):
            m.iri, m.link_method, m.link_score = scored[0][1], "fuzzy", round(scored[0][0], 4)
            return
        if self.options.get("linking_embeddings", False):
            self._embedding_link(m, idx, candidates, threshold, ctx)

    def _embedding_link(
        self,
        m: Mention,
        idx: _Index,
        candidates: list[tuple[str, str]],
        threshold: float,
        ctx: Context,
    ) -> None:
        def factory(entry: Any, cache: str) -> Any:
            from sentence_transformers import SentenceTransformer

            return SentenceTransformer(
                entry.hub_id, revision=entry.revision, cache_folder=cache, device=self.loader.device
            )

        model = self.loader.get("minilm-multilingual", factory)
        key = ctx.profile.profile_hash
        if key not in self._emb:
            iris = sorted(idx.definitions)
            vecs = model.encode([idx.definitions[i] for i in iris], normalize_embeddings=True)
            self._emb[key] = (iris, vecs)
        iris, vecs = self._emb[key]
        allowed = {iri for _, iri in candidates}
        q = model.encode([m.text], normalize_embeddings=True)[0]
        best_iri, best = None, -1.0
        for iri, v in zip(iris, vecs, strict=True):
            if iri in allowed:
                score = float((q * v).sum())
                if score > best or (score == best and best_iri is not None and iri < best_iri):
                    best_iri, best = iri, score
        if best_iri is not None and best >= threshold:
            m.iri, m.link_method, m.link_score = best_iri, "embedding", round(best, 4)
