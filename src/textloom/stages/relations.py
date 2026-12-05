"""Relations between mentions (FR-EXT-04, FR-EXT-06; ADR 0010).

Two extractors, both limited to the profile's properties:

- ``rules``: in a sentence, a pair of mentions with a cue word of the property label between
  them (matched by lemma), e.g. "X, directed by Y" for ``director``. "the <cue> of B is A"
  reverses the direction. Cheap and transparent; the ``rules`` benchmark baseline.
- ``relex``: GLiNER-relex (``gliner-relex-base``) with its own entity detection (class labels
  plus literal labels) and relation labels from the profile's properties. Heads and tails are
  aligned to the mentions already found; unaligned spans become typed entity mentions or
  literal values.

Every candidate must satisfy domain and range, subclasses included (FR-EXT-04); properties
without a declared domain or range accept any type there. Cross-sentence pairs are allowed
within ``relation_window`` sentences (default 0: same sentence) (FR-EXT-06).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection
from typing import Any, ClassVar

from textloom.languages import get_pack
from textloom.languages.base import CHAR_SCRIPT_LANGUAGES
from textloom.ontology.labels import property_name, property_names
from textloom.pipeline.model import Mention, ValueMention, mention_id, trim_span
from textloom.pipeline.runtime import Context, ModelLoader, RelationCandidate, domain_range_mode
from textloom.stages.mentions_gliner import gliner_labels, label_language, load_gliner
from textloom.stages.references import proper_name_span, resolve_references
from textloom.stages.values import convert

_LITERAL_LABELS = {"number": "number", "date": "date", "year": "year", "text": "text"}
_STOP = {"of", "the", "a", "an", "has", "is", "in", "by", "to", "at", "for", "on", "and"}


def property_words(label: str) -> list[str]:
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", label).replace("_", " ").lower().split()
    return [w for w in words if w not in _STOP] or words


def relation_label(label: str) -> str:
    return " ".join(re.sub(r"([a-z])([A-Z])", r"\1 \2", label).replace("_", " ").lower().split())


def _stem(word: str, suffixes: tuple[str, ...]) -> str:
    for suffix in suffixes:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def cue_matches(token: str, cues: Collection[str], suffixes: tuple[str, ...]) -> bool:
    """A token is a cue of a property when it is one of its words, or of the same word family
    by the language pack's derivational suffixes ("composed" for ``composer``)."""
    if token in cues:
        return True
    if not suffixes:
        return False
    stem = _stem(token, suffixes)
    return any(_stem(c, suffixes) == stem for c in cues)


def relex_class_labels(
    labels: dict[str, list[str]], constrained: set[str], limit: int = 25
) -> list[str]:
    """At most ``limit`` class labels for GLiNER-relex's prompt: labels of classes that are a
    domain or range come first (they decide which relations survive), then the others, both
    alphabetically; the result is sorted so the prompt is deterministic."""
    first = sorted(k for k, iris in labels.items() if set(iris) & constrained)
    rest = sorted(k for k in labels if k not in set(first))
    return sorted((first + rest)[:limit])


class RelationsStage:
    name: ClassVar[str] = "relations"
    models: ClassVar[tuple[str, ...]] = ()
    optional_models: ClassVar[tuple[str, ...]] = ("gliner-relex-base",)
    inputs: ClassVar[tuple[str, ...]] = ("linked_mentions", "values")
    outputs: ClassVar[tuple[str, ...]] = ("relations",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options
        self.soft = domain_range_mode(options) == "soft"
        self._cue_cache: dict[
            tuple[str, str, str], tuple[frozenset[str], tuple[str, ...], bool]
        ] = {}

    def run(self, ctx: Context) -> None:
        extractors = self.options.get("relation_extractors", ["rules", "relex"])
        ancestors = {c.iri: c.ancestors for c in ctx.profile.body.concepts}
        if "rules" in extractors:
            self._rules(ctx, ancestors)
        if "relex" in extractors and (ctx.profile.body.relations or ctx.profile.body.values):
            self._relex(ctx, ancestors)
        if self.options.get("resolve_references", True):
            self._resolve_references(ctx, ancestors)

    def _proper_names(self, ctx: Context, classes: set[str]) -> None:
        """A class word preceded by proper nouns ("Abilene Regional Airport") becomes a named
        mention of that class, unless an entity mention already covers it (ADR 0023)."""
        units = {u.index: u for u in ctx.doc.units}
        tokens: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
        for sent in ctx.sentences:
            sdoc = ctx.spacy_docs.get(sent.unit)
            if sdoc is None:
                continue
            base = units[sent.unit].start
            for tok in sdoc:
                pos = base + tok.idx
                if sent.start <= pos < sent.end:
                    tokens[sent.index].append((tok.text, tok.pos_, pos))
        entities = [m for m in ctx.mentions if m.is_entity]
        for m in list(ctx.mentions):
            if m.iri not in classes or any(e.start <= m.start and m.end <= e.end for e in entities):
                continue
            span = proper_name_span(tokens.get(m.sentence, []), m.start, m.end)
            if span is None:
                continue
            start, end = trim_span(ctx.doc.text, *span)
            if start >= m.start:
                continue
            name = Mention(
                id=mention_id(ctx.doc.sha256, start, end, "proper_name"),
                start=start,
                end=end,
                text=ctx.doc.text[start:end],
                sentence=m.sentence,
                page=m.page,
                extractor="proper_name",
                score=m.score,
                entity_class=m.iri,
            )
            ctx.mentions.append(name)
            entities.append(name)

    def _resolve_references(self, ctx: Context, ancestors: dict[str, list[str]]) -> None:
        """Weak subjects and objects ("College", "It") -> the named mention (ADR 0023)."""
        langs = ctx.languages()
        packs = [get_pack(lang) for lang in langs]
        class_words: dict[str, str] = {}
        for c in ctx.profile.body.concepts:
            words = [c.pref_label or "", *c.labels.get("en", []), *c.labels.get("", [])]
            words += [w for lang in langs for w in c.labels.get(lang, [])]
            for w in words:
                if w.strip():
                    class_words.setdefault(w.strip().lower(), c.iri)
        self._proper_names(ctx, set(class_words.values()))
        domains = {r.iri: r.domain_expanded for r in ctx.profile.body.relations}
        domains.update({v.iri: v.domain_expanded for v in ctx.profile.body.values})
        ctx.relations = resolve_references(
            ctx.mentions,
            ctx.relations,
            class_words=class_words,
            pronouns=frozenset[str]().union(*(p.pronouns for p in packs)),
            articles=tuple(dict.fromkeys(a for p in packs for a in p.articles)),
            ancestors=ancestors,
            domains=domains,
        )

    # ---------------------------------------------------------------- domain / range

    @staticmethod
    def _fits(classes: set[str], allowed: list[str]) -> bool:
        return not allowed or bool(classes & set(allowed))

    def allows(self, classes: set[str], allowed: list[str], extractor: str) -> bool:
        """Domain/range gate. In soft mode (ADR 0022) a relation a model proposed passes even
        when the types do not fit; validation then sends its fact to review. The cue rules
        stay strict: they use the types to choose the direction."""
        return self._fits(classes, allowed) or (self.soft and extractor != "rules")

    # ---------------------------------------------------------------- rules

    def _rules(self, ctx: Context, ancestors: dict[str, list[str]]) -> None:
        window = int(self.options.get("relation_window", 0))
        lemmas = self._sentence_lemmas(ctx)
        by_sentence: dict[int, list[Mention]] = defaultdict(list)
        for m in ctx.mentions:
            if m.iri or m.entity_class:
                by_sentence[m.sentence].append(m)
        self._type_signature(ctx, ancestors, by_sentence)
        for rel in ctx.profile.body.relations:
            for sent in ctx.sentences:
                cues, suffixes, chars = self._cues(ctx, rel, sent.language)
                group = [
                    m
                    for s in range(sent.index - window, sent.index + window + 1)
                    for m in by_sentence.get(s, [])
                ]
                for a in group:
                    for b in group:
                        if a.id == b.id or a.start >= b.start:
                            continue
                        if chars:  # scripts without spaces: the label as a substring
                            gap = ctx.doc.text[a.end : b.start].casefold()
                            cue_hits = [a.end for cue in cues if cue in gap]
                        else:
                            between = lemmas.get(sent.index, [])
                            cue_hits = [
                                p
                                for p, lem in between
                                if a.end <= p < b.start and cue_matches(lem, cues, suffixes)
                            ]
                        if not cue_hits:
                            continue
                        # "A is the <cue> of B" -> rel(B, A); otherwise text order first.
                        text_between = ctx.doc.text[a.end : b.start].lower()
                        inverse = bool(re.search(r"\b(of|de|do|da)\s*(the\s+)?$", text_between))
                        pairs = [(b, a), (a, b)] if inverse else [(a, b), (b, a)]
                        for subj, obj in pairs:
                            if self._fits(
                                subj.types(ancestors), rel.domain_expanded
                            ) and self._fits(obj.types(ancestors), rel.range_expanded):
                                ctx.relations.append(
                                    RelationCandidate(
                                        subject=subj,
                                        predicate=rel.iri,
                                        object=obj,
                                        score=0.6,
                                        extractor="rules",
                                        sentence=sent.index,
                                    )
                                )
                                break

    def _cues(
        self, ctx: Context, rel: Any, language: str
    ) -> tuple[frozenset[str], tuple[str, ...], bool]:
        """Cue words of a property for text in ``language`` (ADR 0028): words of its labels
        and alternative labels in that language (the profile's label when it has none), minus
        the language's stop words and words under three letters (four without a stop-word
        list). For scripts written without
        spaces, the whole labels, matched as substrings."""
        key = (ctx.profile.profile_hash, rel.iri, language)  # one stage serves many profiles
        if key not in self._cue_cache:
            pack = get_pack(language)
            # Cue words always come from the text's language (rules read the text itself);
            # ``label_language`` only decides the names given to the zero-shot models.
            names = property_names(rel, language)
            chars = language.split("-")[0] in CHAR_SCRIPT_LANGUAGES
            if chars:
                cues = frozenset(n.casefold() for n in names if n)
            elif names == [rel.label]:  # only the main label: its words, as before ADR 0028
                cues = frozenset(property_words(rel.label))
            else:
                stop = pack.stopwords | _STOP
                words = {w for n in names for w in property_words(n)}
                # Without the language's stop words, short function words ("aus", "von") are
                # dropped by length.
                shortest = 3 if pack.stopwords else 4
                cues = frozenset(w for w in words if w not in stop and len(w) >= shortest)
                if not cues:
                    cues = frozenset(property_words(rel.label))
            self._cue_cache[key] = (cues, pack.derivational_suffixes, chars)
        return self._cue_cache[key]

    def _type_signature(
        self, ctx: Context, ancestors: dict[str, list[str]], by_sentence: dict[int, list[Mention]]
    ) -> None:
        """A pair whose types fit exactly one relation of the ontology (both declared) gets
        that relation at a low score: "AWH College ... India" -> country(University, Country)."""
        rels = [r for r in ctx.profile.body.relations if r.domain and r.range]
        for sent in ctx.sentences:
            group = by_sentence.get(sent.index, [])
            for a in group:
                for b in group:
                    if a.id == b.id:
                        continue
                    ta, tb = a.types(ancestors), b.types(ancestors)
                    fitting = [
                        r
                        for r in rels
                        if ta & set(r.domain_expanded) and tb & set(r.range_expanded)
                    ]
                    if len(fitting) == 1:
                        ctx.relations.append(
                            RelationCandidate(
                                subject=a,
                                predicate=fitting[0].iri,
                                object=b,
                                score=0.5,
                                extractor="rules",
                                sentence=sent.index,
                            )
                        )

    def _sentence_lemmas(self, ctx: Context) -> dict[int, list[tuple[int, str]]]:
        out: dict[int, list[tuple[int, str]]] = defaultdict(list)
        units = {u.index: u for u in ctx.doc.units}
        for sent in ctx.sentences:
            sdoc = ctx.spacy_docs.get(sent.unit)
            if sdoc is None:
                continue
            base = units[sent.unit].start
            for tok in sdoc:
                pos = base + tok.idx
                if sent.start <= pos < sent.end:
                    lemma = (tok.lemma_ or tok.text).lower()
                    out[sent.index].append((pos, lemma))
                    out[sent.index].append((pos, tok.text.lower()))
        return out

    # ---------------------------------------------------------------- relex

    def _relex(self, ctx: Context, ancestors: dict[str, list[str]]) -> None:
        """GLiNER-relex with its own entity detection; heads and tails are aligned to the
        mentions already found (best overlap), otherwise they become new entity mentions or
        literal values."""
        if not ctx.sentences:
            return
        model: Any = None
        all_max = int(self.options.get("gliner_all_concepts_max", 60))
        value_props = {v.iri: v for v in ctx.profile.body.values}
        rel_by_iri = {r.iri: r for r in ctx.profile.body.relations}
        constrained = {c for r in ctx.profile.body.relations for c in (*r.domain, *r.range)}
        constrained |= {c for v in ctx.profile.body.values for c in v.domain}
        # Sentences of each language get class and relation names in that language (ADR 0028).
        groups: dict[str, list[Any]] = {}
        for sent in ctx.sentences:
            groups.setdefault(sent.language, []).append(sent)
        for lang, sents in groups.items():
            names_in = label_language(self.options, lang)
            labels = gliner_labels(ctx.profile, all_max, names_in)
            props: dict[str, str] = {}
            for r in ctx.profile.body.relations:
                name = property_name(r, names_in) if names_in else r.label
                props.setdefault(relation_label(name), r.iri)
            for v in ctx.profile.body.values:
                name = property_name(v, names_in) if names_in else v.label
                props.setdefault(relation_label(name), v.iri)
            if not props:
                return
            class_labels = relex_class_labels(labels, constrained)
            entity_labels = class_labels + (sorted(_LITERAL_LABELS) if value_props else [])
            model = model or load_gliner(self.loader, "gliner-relex-base")
            texts = [ctx.doc.text[s.start : s.end] for s in sents]
            _ents, rels = model.inference(
                texts=texts,
                labels=entity_labels,
                relations=sorted(props),
                flat_ner=True,
                threshold=ctx.threshold("mention", 0.5),
                relation_threshold=ctx.threshold("relation", 0.6),
                return_relations=True,
                batch_size=8,
            )
            for sent, predicted in zip(sents, rels, strict=True):
                for r in predicted:
                    prop = props.get(r["relation"])
                    if prop is None:
                        continue
                    score = round(float(r["score"]), 6)
                    head = self._align(ctx, sent, r["head"], labels, as_value=False)
                    if not isinstance(head, Mention):
                        continue
                    if prop in value_props:
                        vp = value_props[prop]
                        tail = self._align(ctx, sent, r["tail"], labels, as_value=True)
                        if not isinstance(tail, ValueMention):
                            continue
                        value = convert(tail, vp.unit) if tail.kind == "number" else tail.value
                        if value is None or not self.allows(
                            head.types(ancestors), vp.domain_expanded, "relex"
                        ):
                            continue
                        bound = tail.model_copy(update={"value": value, "unit": vp.unit})
                        ctx.relations.append(
                            RelationCandidate(
                                subject=head,
                                predicate=prop,
                                object=bound,
                                score=score,
                                extractor="relex",
                                sentence=sent.index,
                            )
                        )
                        continue
                    rel = rel_by_iri[prop]
                    literal_tail = str(r["tail"].get("type") or "") in _LITERAL_LABELS
                    if not rel.range and literal_tail:
                        # No declared range: a literal tail ("publication date": 2010) is allowed.
                        value = self._align(ctx, sent, r["tail"], labels, as_value=True)
                        if isinstance(value, ValueMention) and self.allows(
                            head.types(ancestors), rel.domain_expanded, "relex"
                        ):
                            ctx.relations.append(
                                RelationCandidate(
                                    subject=head,
                                    predicate=prop,
                                    object=value,
                                    score=score,
                                    extractor="relex",
                                    sentence=sent.index,
                                )
                            )
                        continue
                    tail = self._align(ctx, sent, r["tail"], labels, as_value=False)
                    if not isinstance(tail, Mention) or tail.id == head.id:
                        continue
                    if self.allows(
                        head.types(ancestors), rel.domain_expanded, "relex"
                    ) and self.allows(tail.types(ancestors), rel.range_expanded, "relex"):
                        ctx.relations.append(
                            RelationCandidate(
                                subject=head,
                                predicate=prop,
                                object=tail,
                                score=score,
                                extractor="relex",
                                sentence=sent.index,
                            )
                        )

    def _align(
        self,
        ctx: Context,
        sent: Any,
        span: dict[str, Any],
        labels: dict[str, list[str]],
        as_value: bool,
    ) -> Mention | ValueMention | None:
        start, end = sent.start + int(span["start"]), sent.start + int(span["end"])
        if as_value:
            for v in ctx.values:
                if v.start < end and start < v.end:
                    return v
            text = ctx.doc.text[start:end]
            return ValueMention(
                start=start,
                end=end,
                text=text,
                sentence=sent.index,
                value=text.strip().strip('"'),
                datatype=None,
                unit=None,
                kind="string",
            )
        best: Mention | None = None
        best_overlap = 0
        for m in ctx.mentions:
            if m.sentence != sent.index or not (m.iri or m.entity_class):
                continue
            overlap = min(end, m.end) - max(start, m.start)
            if overlap > best_overlap:
                best, best_overlap = m, overlap
        if best is not None and best_overlap >= 0.5 * (end - start):
            return best
        label = str(span.get("type") or "")
        classes = labels.get(label)
        if not classes:
            return None
        start, end = trim_span(ctx.doc.text, start, end)
        if start >= end:
            return None
        m = Mention(
            id=mention_id(ctx.doc.sha256, start, end, "relex"),
            start=start,
            end=end,
            text=ctx.doc.text[start:end],
            sentence=sent.index,
            page=sent.page,
            extractor="relex",
            score=0.6,
            entity_class=classes[0],
        )
        ctx.mentions.append(m)
        return m
