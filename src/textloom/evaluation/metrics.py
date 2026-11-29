"""Text2KGBench metrics, re-implemented from ``src/evaluation/run_eval.py`` at the pinned
commit (FR-EVAL-03; ADR 0013).

Per sentence:

- a triple key is subject + relation + object, each lowercased with whitespace and
  underscores removed;
- system triples are first filtered to relations that occur in the sentence's gold triples
  (spaces as underscores);
- P = correct / filtered system triples, R = correct / gold triples, F1 harmonic mean
  (0 when nothing is predicted);
- ontology conformance OC = share of *all* system triples whose relation (spaces as
  underscores) is an ontology relation; RH = 1 - OC; OC = 1 with no triples;
- subject (object) hallucination SH (OH) = share of system triples whose cleaned subject
  (object) is not a substring of the cleaned sentence + concept labels. Cleaning: word
  tokens, Porter stems, joined, lowercased, without whitespace or underscores.

Per ontology the averages run over all gold sentences; the global figure is the mean of the
per-ontology averages. Tokenisation uses NLTK's ``NLTKWordTokenizer`` directly (the script's
``word_tokenize`` also sentence-splits with Punkt, which needs a data download; the effect on
this check is limited to periods at sentence ends).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from statistics import mean
from typing import Any

Triple = tuple[str, str, str]


def _norm_part(text: str) -> str:
    return re.sub(r"[\s_]+", "", text).lower()


def triple_key(t: Triple) -> str:
    return _norm_part(t[0]) + _norm_part(t[1]) + _norm_part(t[2])


@lru_cache(maxsize=1)
def _nltk() -> tuple[Any, Any]:
    from nltk.stem import PorterStemmer
    from nltk.tokenize import NLTKWordTokenizer

    return NLTKWordTokenizer(), PorterStemmer()


def clean(text: str) -> str:
    tokenizer, stemmer = _nltk()
    stems = [stemmer.stem(tok) for tok in tokenizer.tokenize(text)]
    return re.sub(r"[\s_]+", "", "".join(stems)).lower().replace("01januari", "")


@dataclass
class SentenceScore:
    p: float
    r: float
    f1: float
    oc: float
    sh: float
    oh: float


def score_sentence(
    gold: Sequence[Triple],
    system: Sequence[Triple],
    sentence: str,
    ontology_relations: Sequence[str],
    concept_labels: Sequence[str],
) -> SentenceScore:
    gold_rels = {g[1].replace(" ", "_") for g in gold}
    filtered = {triple_key(t) for t in system if t[1].replace(" ", "_") in gold_rels}
    gold_keys = {triple_key(g) for g in gold}
    correct = len(filtered & gold_keys)
    p = correct / len(filtered) if filtered else 0.0
    r = correct / len(gold_keys) if gold_keys else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    if not system:
        return SentenceScore(p, r, f1, 1.0, 0.0, 0.0)
    ont = {rel.replace(" ", "_") for rel in ontology_relations}
    oc = sum(1 for t in system if t[1].replace(" ", "_") in ont) / len(system)
    context = clean(sentence + " ".join(concept_labels))
    sh = sum(1 for t in system if clean(t[0]) not in context) / len(system)
    oh = sum(1 for t in system if clean(t[2]) not in context) / len(system)
    return SentenceScore(p, r, f1, oc, sh, oh)


@dataclass
class OntologyScore:
    ontology: str
    sentences: int
    scores: list[SentenceScore] = field(default_factory=list[SentenceScore])

    def average(self) -> dict[str, float]:
        if not self.scores:
            return {k: 0.0 for k in ("p", "r", "f1", "oc", "sh", "oh")}
        return {
            k: mean(getattr(s, k) for s in self.scores) for k in ("p", "r", "f1", "oc", "sh", "oh")
        }


def global_average(per_ontology: Sequence[OntologyScore]) -> dict[str, float]:
    avgs = [o.average() for o in per_ontology if o.scores]
    if not avgs:
        return {k: 0.0 for k in ("p", "r", "f1", "oc", "sh", "oh")}
    return {k: round(mean(a[k] for a in avgs), 4) for k in avgs[0]}
