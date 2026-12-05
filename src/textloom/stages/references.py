"""Light reference resolution for relation arguments (FR-EXT-06; ADR 0023).

After the relations stage, a candidate whose subject or object is a weak reference gets the
named mention it refers to, so a fact is about "AWH Engineering College", not "College" or
"It". Rules, in order, for an entity or concept mention:

1. **Contained span**: a longer named mention in the same sentence covers it -> the longest.
2. **Class word** (the text, without articles, is a class label, "the airport", or linking
   tied the mention to a class): the nearest
   named mention of that class (or a subclass) in the same or the previous sentence, earlier
   ones first. Without one, the mention stays: in many domains facts are about the concept
   itself ("Aging lasts 18 months").
3. **Pronoun** (from the language pack): among named mentions earlier in the document, those
   whose types fit the relation's domain (subject) when any do; then the first one of the
   nearest sentence.

``proper_name_span`` adds the names the mention stages miss: a class word preceded by proper
nouns in the same sentence ("Abilene Regional Airport") is a named mention of that class.

A resolution never makes a relation link an entity to itself, and values are never touched.
The evidence of the fact stays the passage where the relation was read.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from textloom.pipeline.model import Mention, ValueMention
from textloom.pipeline.runtime import RelationCandidate


def _key(text: str, articles: Sequence[str]) -> str:
    words = text.lower().split()
    while words and words[0] in articles:
        words = words[1:]
    return " ".join(words)


def _types(m: Mention, ancestors: Mapping[str, list[str]]) -> set[str]:
    return m.types(dict(ancestors))


def resolve_references(
    mentions: Sequence[Mention],
    relations: Sequence[RelationCandidate],
    *,
    class_words: Mapping[str, str],
    pronouns: frozenset[str],
    articles: Sequence[str],
    ancestors: Mapping[str, list[str]],
    domains: Mapping[str, list[str]],
) -> list[RelationCandidate]:
    """The relation candidates with weak subjects and objects replaced (pure function)."""

    classes = set(class_words.values())

    def class_of(m: Mention) -> str | None:
        return class_words.get(_key(m.text, articles)) or (m.iri if m.iri in classes else None)

    def kind(m: Mention) -> str:
        if _key(m.text, articles) in pronouns:
            return "pronoun"
        if class_of(m) is not None:
            return "class_word"
        return "name"

    entities = [x for x in mentions if x.iri or x.entity_class]
    names = sorted((x for x in entities if kind(x) == "name"), key=lambda x: (x.start, x.end))

    def contained(m: Mention) -> Mention | None:
        covers = [
            n
            for n in names
            if n.sentence == m.sentence
            and n.start <= m.start
            and m.end <= n.end
            and (n.end - n.start) > (m.end - m.start)
        ]
        return max(covers, key=lambda n: (n.end - n.start, -n.start)) if covers else None

    def by_class(m: Mention) -> Mention | None:
        cls = class_of(m)
        near = [
            n
            for n in names
            if m.sentence - 1 <= n.sentence <= m.sentence and cls in _types(n, ancestors)
        ]
        before = [n for n in near if n.start < m.start]
        if before:
            return before[-1]
        return near[0] if near else None

    def antecedent(m: Mention, domain: list[str]) -> Mention | None:
        pool = [n for n in names if n.start < m.start]
        if domain:
            fitting = [n for n in pool if _types(n, ancestors) & set(domain)]
            pool = fitting or pool
        if not pool:
            return None
        nearest = max(n.sentence for n in pool)
        return min((n for n in pool if n.sentence == nearest), key=lambda n: n.start)

    def resolve(m: Mention, domain: list[str]) -> Mention:
        if not (m.iri or m.entity_class):
            return m
        wider = contained(m)
        if wider is not None:
            return wider
        k = kind(m)
        if k == "class_word":
            return by_class(m) or m
        if k == "pronoun":
            return antecedent(m, domain) or m
        return m

    out: list[RelationCandidate] = []
    for rc in relations:
        subject = resolve(rc.subject, list(domains.get(rc.predicate, [])))
        obj: Mention | ValueMention = rc.object
        if isinstance(obj, Mention):
            obj = resolve(obj, [])
        if isinstance(obj, Mention) and obj.id == subject.id:
            subject, obj = rc.subject, rc.object  # never an entity related to itself
        out.append(replace(rc, subject=subject, object=obj))
    return out


def proper_name_span(
    tokens: Sequence[tuple[str, str, int]], start: int, end: int
) -> tuple[int, int] | None:
    """``tokens`` are (text, coarse POS, absolute offset) of one sentence. When the class word
    at ``start``..``end`` is preceded by proper nouns, the span of the whole name."""
    idx = next((i for i, t in enumerate(tokens) if t[2] == start), None)
    if idx is None:
        return None
    first = idx
    while first > 0 and tokens[first - 1][1] == "PROPN":
        first -= 1
    return (tokens[first][2], end) if first < idx else None
