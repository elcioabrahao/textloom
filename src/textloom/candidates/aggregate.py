"""Corpus-level aggregation of candidate occurrences (FR-CAN-01, -03, -04).

- **Terms**: C-value over the corpus, ``log2(words + 1) * (f(a) - mean f of longer terms
  that contain a)``. Single observations survive only with a definitional passage, a
  zero-shot mention or a known parent.
- **Synonyms, hierarchy**: support across documents and the best pattern score.
- **Associations**: pointwise mutual information over sentences that mention concepts,
  ``log2(P(a, b) / (P(a) P(b)))``. Kept with at least ``min_pair`` sentences and PMI >= 1, and
  only between concepts not already in a broader/narrower line.

Deterministic: ties broken by key, evidence by position.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import cast

from textloom.candidates.model import STAGE_OF, Candidate, Method, Occurrence, norm_label
from textloom.ontology.profile import Profile

MAX_EVIDENCE = 5


@dataclass
class CorpusStats:
    sentences_with_concepts: int = 0
    concept_sentences: dict[str, int] = field(default_factory=dict[str, int])

    def add(self, stats: dict[str, object]) -> None:
        n = stats.get("sentences_with_concepts")
        self.sentences_with_concepts += int(n) if isinstance(n, int) else 0
        counts: object = stats.get("concept_sentences")
        if isinstance(counts, dict):
            for k, v in cast(dict[object, object], counts).items():
                if isinstance(v, int):
                    self.concept_sentences[str(k)] = self.concept_sentences.get(str(k), 0) + v


def _confidence_from_cvalue(c: float) -> float:
    return round(max(0.05, min(0.99, 1 - math.exp(-max(c, 0.0) / 2.0))), 4)


def aggregate(
    observations: Iterable[tuple[str, Occurrence]],  # (document uri, occurrence)
    stats: CorpusStats,
    profile: Profile,
    *,
    min_pair: int = 2,
    min_pmi: float = 1.0,
) -> list[Candidate]:
    groups: dict[str, list[tuple[str, Occurrence]]] = defaultdict(list)
    for doc, occ in observations:
        groups[occ.key()].append((doc, occ))
    ancestors = {c.iri: set(c.ancestors) for c in profile.body.concepts}

    term_freq: dict[str, int] = {}
    for items in groups.values():
        o = items[0][1]
        if o.kind == "term":
            term_freq[norm_label(o.label)] = term_freq.get(norm_label(o.label), 0) + len(items)

    out: list[Candidate] = []
    for key, items in sorted(groups.items()):
        first = items[0][1]
        docs = sorted({d for d, _ in items})
        ordered = sorted(items, key=lambda x: (x[0], x[1].evidence.start))
        evidence = [o.evidence for _d, o in ordered][:MAX_EVIDENCE]
        definitional = [o.evidence for _d, o in ordered if o.definitional][:MAX_EVIDENCE]
        methods: list[Method] = sorted({o.method for _d, o in items})
        best = max(o.score for _d, o in items)
        score = 0.0
        if first.kind == "term":
            label = norm_label(first.label)
            words = len(label.split())
            longer = [
                f
                for t, f in term_freq.items()
                if t != label and re.search(rf"(?<!\w){re.escape(label)}(?!\w)", t)
            ]
            f = len(items)
            score = math.log2(words + 1) * (f - (sum(longer) / len(longer) if longer else 0))
            strong = (
                bool(definitional)
                or "nlp_named_entity" in methods
                or (any(o.parent for _d, o in items) and words > 1)
            )
            if f < 2 and not strong:
                continue
            confidence = max(_confidence_from_cvalue(score), best if strong else 0.0)
            parents = [o.parent for _d, o in items if o.parent]
            if parents:
                first = first.model_copy(
                    update={"parent": max(sorted(set(parents)), key=parents.count)}
                )
            if words == 1 and f < 3 and not strong:
                continue  # a single common noun needs more evidence
        elif first.kind == "related":
            a, b = sorted([first.concept or "", first.other or ""])
            if b in ancestors.get(a, set()) or a in ancestors.get(b, set()):
                continue
            pair = len(items)
            n = max(stats.sentences_with_concepts, 1)
            pa = stats.concept_sentences.get(a, 0) / n
            pb = stats.concept_sentences.get(b, 0) / n
            if pair < min_pair or not pa or not pb:
                continue
            score = math.log2((pair / n) / (pa * pb))
            if score < min_pmi:
                continue
            confidence = round(
                min(0.95, (1 / (1 + math.exp(-(score - 1)))) * min(1, pair / 5) + 0.2), 4
            )
        else:
            confidence = round(min(0.99, best + 0.05 * (len(docs) - 1)), 4)
        out.append(
            Candidate(
                key=key,
                kind=first.kind,
                stage=STAGE_OF[first.kind],
                label=first.label,
                concept=first.concept,
                parent=first.parent,
                other=first.other,
                methods=methods,
                support_documents=len(docs),
                occurrences=len(items),
                confidence=round(confidence, 4),
                score=round(score, 4),
                evidence=evidence,
                definitional_passages=definitional,
            )
        )
    return sorted(out, key=lambda c: (c.kind, -c.confidence, c.key))
