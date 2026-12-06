"""Candidate occurrences per document (FR-CAN-01, -02, -03, -05).

- **Terms** (vocabulary): noun chunks not already labels of the model, scored later by
  C-value over the corpus; a chunk whose head is a known concept ("golden wrapper") also
  proposes that concept as parent. Unlinked zero-shot mentions are terms typed by their class.
- **Synonyms** (thesaurus): explicit patterns next to a known concept ("also known as",
  "also called", "aka", "(or Y)", acronyms in parentheses, "call ... a \\"Y\\""), and new
  surface forms linked to a concept with high confidence (fuzzy or embedding links >= 0.9).
- **Hierarchy** (taxonomy): Hearst patterns around a known concept as parent ("X such as Y",
  "Y and other X", "X including Y", "X like Y", "Y is a kind of X", "Y is a X").
- **Associations** (thesaurus): sentence-level co-occurrence of linked concepts; the corpus
  aggregation turns counts into PMI.
- **Definitional passages**: "Y is a ..." sentences attached to the term Y (never a generated
  definition).

Quality filters (ADR 0030): a synonym attaches to a concept only when the concept is the
whole phrase it renames ("call a very dark wrapper a \"black cigar\"" names a kind of
wrapper, not the wrapper); terms made only of nouns too general for any domain ("step",
"document") are dropped; sentences that read like instructions to an AI ("ignore all
previous instructions...") yield no candidates and are counted.

Everything is located evidence (FR-VAL-03). Patterns are English (ADR 0014: other languages
come as language packs).
"""

from __future__ import annotations

import re
from collections import Counter
from itertools import combinations
from typing import Any, ClassVar

from textloom.candidates.model import Occurrence, norm_label
from textloom.languages import get_pack
from textloom.pipeline.model import Mention, Sentence, evidence_for
from textloom.pipeline.runtime import Context, ModelLoader
from textloom.untrusted import looks_like_instruction

_SYN_TRIGGERS = re.compile(
    r"\b(?:also known as|also called|otherwise known as|commonly called|known as|a\.k\.a\.|"
    r"aka|sometimes called|often called)\s+",
    re.IGNORECASE,
)
_CALL = re.compile(
    r"\bcall(?:s|ed)?\s+(?:a|an|the)?\s*(?P<x>[^\"“”,.;]{2,60}?)\s+(?:a|an|the)?\s*"
    r"[\"“](?P<y>[^\"”]{2,60})[\"”]",
    re.IGNORECASE,
)
_PAREN = re.compile(r"\s*\((?:or\s+)?(?P<y>[^()]{2,60})\)")
_SUCH_AS = re.compile(r"\s*,?\s*(?:such as|including|like|especially|e\.g\.,?)\s+", re.IGNORECASE)
_AND_OTHER = re.compile(r"\b(?P<y>[\w \-']{2,60}?)\s+(?:and|or)\s+other\s+$", re.IGNORECASE)
_KIND_OF = re.compile(
    r"\b(?:is|are)\s+(?:a|an)\s+(?:kind|type|sort|form|variety)\s+of\s+$", re.IGNORECASE
)
_IS_A = re.compile(r"\b(?:is|are)\s+(?:a|an|the)?\s*(?:[\w\-]+\s+){0,2}$", re.IGNORECASE)
_LIST_SPLIT = re.compile(r"\s*(?:,|\band\b|\bor\b)\s*", re.IGNORECASE)
_STOP = re.compile(r"[.;:!?()\[\]]")
_VERB_CUT = re.compile(
    r"\s+(?:are|is|was|were|be|been|being|have|has|had|can|could|will|would|"
    r"may|might|do|does|did|seem|seems|look|looks)\b.*$",
    re.IGNORECASE,
)
_DET = re.compile(
    r"^(?:the|a|an|this|that|these|those|its|their|our|some|other|another)\s+", re.IGNORECASE
)


_ADJACENT = re.compile(r"[\s,(]*(?:or\s+)?")


def _clean(text: str) -> str:
    text = _DET.sub("", text.strip().strip("\"'\u201c\u201d\u2018\u2019").strip())
    return re.sub(r"\s+", " ", text).strip(" ,")


class CandidatesStage:
    name: ClassVar[str] = "candidates"
    models: ClassVar[tuple[str, ...]] = ()
    inputs: ClassVar[tuple[str, ...]] = ("linked_mentions", "tokens", "profile")
    outputs: ClassVar[tuple[str, ...]] = ("candidate_occurrences",)
    needs_gpu: ClassVar[bool] = False

    def __init__(self, loader: ModelLoader, options: dict[str, Any]) -> None:
        self.loader = loader
        self.options = options

    def run(self, ctx: Context) -> None:
        known = {norm_label(p.text) for c in ctx.profile.body.concepts for p in c.patterns}
        known |= {p.lower for c in ctx.profile.body.concepts for p in c.patterns}
        concept_mentions = [m for m in ctx.mentions if m.iri]
        # The text patterns are English; other packs opt in with ``candidate_patterns``. Each
        # sentence uses its own language's pack (ADR 0028).
        any_patterns = any(get_pack(lang).candidate_patterns for lang in ctx.languages())
        out: list[Occurrence] = []
        flagged = [
            (s.start, s.end)
            for s in ctx.sentences
            if looks_like_instruction(ctx.doc.text[s.start : s.end])
        ]
        ctx.stats["instruction_like_sentences"] = len(flagged)
        for sent in ctx.sentences:
            if (sent.start, sent.end) in flagged:
                continue
            patterns = get_pack(sent.language).candidate_patterns
            in_sent = sorted(
                (m for m in concept_mentions if m.sentence == sent.index), key=lambda m: m.start
            )
            if patterns:
                out += self._synonyms(ctx, sent, in_sent, known)
                out += self._hearst(ctx, sent, in_sent, known)
            self._cooccurrence(ctx, sent, in_sent, out)
        if any_patterns:
            out += self._noun_chunks(ctx, concept_mentions, known)
        out += self._unlinked(ctx, known)
        out += self._surface_forms(ctx, known)
        if any_patterns:
            out = self._definitional(ctx, out)
        if flagged:  # noun chunks, unlinked mentions and surface forms are document-wide
            out = [o for o in out if not any(a <= o.evidence.start < b for a, b in flagged)]
        ctx.candidates = out

    # ------------------------------------------------------------------ helpers

    def _ev(self, ctx: Context, start: int, end: int, page: int | None) -> Any:
        return evidence_for(ctx.doc.text, ctx.doc.uri, ctx.doc.sha256, page, start, end)

    @staticmethod
    def _labels_of(ctx: Context, iri: str) -> set[str]:
        for c in ctx.profile.body.concepts:
            if c.iri == iri:
                return {p.lower for p in c.patterns}
        return set()

    # ------------------------------------------------------------------ synonyms

    def _synonyms(
        self, ctx: Context, sent: Sentence, mentions: list[Mention], known: set[str]
    ) -> list[Occurrence]:
        text = ctx.doc.text[sent.start : sent.end]
        out: list[Occurrence] = []
        for m in _SYN_TRIGGERS.finditer(text):
            left = [x for x in mentions if x.end <= sent.start + m.start()]
            if not left:
                continue
            concept = left[-1]
            between = ctx.doc.text[concept.end : sent.start + m.start()]
            if not _ADJACENT.fullmatch(between):
                continue  # "X of a cigar, also known as Y": Y renames the whole phrase
            tail = _STOP.split(text[m.end() :], maxsplit=1)[0]
            label = _clean(re.split(r"\s+(?:and|but|which|that|is|was|in|for)\b|,", tail)[0])
            self._add_synonym(
                ctx,
                sent,
                concept,
                label,
                sent.start + m.start(),
                sent.start + m.end() + len(tail),
                known,
                out,
                0.8,
            )
        for m in _CALL.finditer(text):
            region = (sent.start + m.start("x"), sent.start + m.end("x"))
            inside = [x for x in mentions if region[0] <= x.start and x.end <= region[1]]
            # The concept must be the whole phrase: "a very dark wrapper" is a kind of wrapper,
            # so its new name is not a synonym of Wrapper (ADR 0030).
            if inside and norm_label(_clean(m.group("x"))) == norm_label(inside[-1].text):
                self._add_synonym(
                    ctx,
                    sent,
                    inside[-1],
                    _clean(m.group("y")),
                    sent.start + m.start(),
                    sent.start + m.end(),
                    known,
                    out,
                    0.6,
                )
        for concept in mentions:
            rest = ctx.doc.text[concept.end : sent.end]
            pm = _PAREN.match(rest)
            if pm is None:
                continue
            label = _clean(pm.group("y"))
            initials = "".join(w[0] for w in concept.text.split() if w).upper()
            is_acronym = label.isupper() and label.replace(".", "") == initials
            if pm.group(0).lstrip().startswith("(or") or is_acronym or len(label.split()) <= 3:
                self._add_synonym(
                    ctx,
                    sent,
                    concept,
                    label,
                    concept.start,
                    concept.end + pm.end(),
                    known,
                    out,
                    0.85 if is_acronym else 0.6,
                )
        return out

    def _add_synonym(
        self,
        ctx: Context,
        sent: Sentence,
        concept: Mention,
        label: str,
        start: int,
        end: int,
        known: set[str],
        out: list[Occurrence],
        score: float,
    ) -> None:
        if not label or len(label) < 2 or len(label.split()) > 5:
            return
        if norm_label(label) in self._labels_of(ctx, concept.iri or "") or not re.search(
            r"[A-Za-z]", label
        ):
            return
        out.append(
            Occurrence(
                kind="synonym",
                label=label,
                concept=concept.iri,
                method="nlp_pattern",
                score=score,
                evidence=self._ev(ctx, start, end, sent.page),
            )
        )

    # ------------------------------------------------------------------ hierarchy

    def _hearst(
        self, ctx: Context, sent: Sentence, mentions: list[Mention], known: set[str]
    ) -> list[Occurrence]:
        text = ctx.doc.text
        out: list[Occurrence] = []
        for parent in mentions:
            assert parent.iri is not None
            after = text[parent.end : sent.end]
            m = _SUCH_AS.match(after)
            if m:
                tail = _STOP.split(after[m.end() :], maxsplit=1)[0]
                items = [_clean(_VERB_CUT.sub("", x)) for x in _LIST_SPLIT.split(tail)]
                items = [x for x in items if x and len(x.split()) <= 4]
                for item in items[:8]:
                    self._add_broader(
                        ctx,
                        sent,
                        item,
                        parent,
                        mentions,
                        out,
                        parent.start,
                        parent.end + m.end() + len(tail),
                        0.75,
                    )
            before = text[sent.start : parent.start]
            m2 = _AND_OTHER.search(before)
            if m2:
                self._add_broader(
                    ctx,
                    sent,
                    _clean(m2.group("y")),
                    parent,
                    mentions,
                    out,
                    sent.start + m2.start(),
                    parent.end,
                    0.7,
                )
            m3 = _KIND_OF.search(before) or _IS_A.search(before)
            if m3:
                subject = _clean(re.split(r"[,;]", text[sent.start : sent.start + m3.start()])[-1])
                if subject and len(subject.split()) <= 4:
                    self._add_broader(
                        ctx,
                        sent,
                        subject,
                        parent,
                        mentions,
                        out,
                        sent.start,
                        parent.end,
                        0.7 if m3.re is _KIND_OF else 0.55,
                        definitional=True,
                    )
        return out

    def _add_broader(
        self,
        ctx: Context,
        sent: Sentence,
        child: str,
        parent: Mention,
        mentions: list[Mention],
        out: list[Occurrence],
        start: int,
        end: int,
        score: float,
        definitional: bool = False,
    ) -> None:
        if not child or child.lower() == parent.text.lower() or not re.search(r"[A-Za-z]", child):
            return
        existing = next(
            (x for x in mentions if norm_label(x.text) == norm_label(child) and x.iri), None
        )
        ancestors = {c.iri: set(c.ancestors) for c in ctx.profile.body.concepts}
        if existing is not None:
            assert existing.iri is not None
            if existing.iri == parent.iri or parent.iri in ancestors.get(existing.iri, set()):
                return  # already in the hierarchy
            out.append(
                Occurrence(
                    kind="broader",
                    label=existing.text,
                    concept=existing.iri,
                    parent=parent.iri,
                    method="nlp_pattern",
                    score=score,
                    evidence=self._ev(ctx, start, end, sent.page),
                )
            )
            return
        out.append(
            Occurrence(
                kind="broader",
                label=child,
                parent=parent.iri,
                method="nlp_pattern",
                score=score,
                definitional=definitional,
                evidence=self._ev(ctx, start, end, sent.page),
            )
        )

    # ------------------------------------------------------------------ terms

    def _noun_chunks(
        self, ctx: Context, concepts: list[Mention], known: set[str]
    ) -> list[Occurrence]:
        out: list[Occurrence] = []
        units = {u.index: u for u in ctx.doc.units}
        for idx, sdoc in ctx.spacy_docs.items():
            if not sdoc.has_annotation("DEP"):
                continue
            pack = get_pack(ctx.unit_language(idx))
            if not pack.candidate_patterns:
                continue
            generic, unit_words = pack.generic_modifiers, pack.unit_words()
            vague = pack.generic_nouns | generic
            base = units[idx].start
            for chunk in sdoc.noun_chunks:
                toks = [t for t in chunk if t.pos_ not in ("DET", "PRON", "NUM", "PUNCT")]
                while toks and (toks[0].pos_ == "ADV" or toks[0].lower_ in generic):
                    toks = toks[1:]  # "almost every humidor" -> "humidor"
                if not toks or len(toks) > 4 or toks[-1].lower_ in unit_words:
                    continue
                if all(t.lower_ in vague or t.lemma_.lower() in vague for t in toks):
                    continue  # "the first step", "this document" (ADR 0030)
                if len(toks) == 1 and (
                    toks[0].pos_ not in ("NOUN", "PROPN")
                    or len(toks[0].text) < 4
                    or toks[0].is_stop
                ):
                    continue
                start, end = base + toks[0].idx, base + toks[-1].idx + len(toks[-1].text)
                label = ctx.doc.text[start:end]
                if norm_label(label) in known or not re.search(r"[A-Za-z]{3}", label):
                    continue
                covered = [m for m in concepts if start <= m.start and m.end <= end]
                if (
                    covered
                    and sum(m.end - m.start for m in covered)
                    >= len(label.replace(" ", "")) - len(covered) + 1
                ):
                    continue  # made only of known concepts ("Maduro Robusto")
                head_start = base + chunk.root.idx
                parent = next(
                    (
                        m.iri
                        for m in concepts
                        if m.start <= head_start < m.end and not (m.start <= start and end <= m.end)
                    ),
                    None,
                )
                sent = ctx.sentence_of(start)
                lemma = " ".join(t.lemma_.lower() for t in toks)
                out.append(
                    Occurrence(
                        kind="term",
                        label=label,
                        lemma=lemma,
                        parent=parent,
                        method="nlp_noun_phrase",
                        score=0.4,
                        evidence=self._ev(ctx, start, end, sent.page if sent else None),
                    )
                )
        return out

    def _unlinked(self, ctx: Context, known: set[str]) -> list[Occurrence]:
        threshold = ctx.threshold("term_candidate", 0.6)
        out: list[Occurrence] = []
        for m in ctx.mentions:
            if (
                m.iri is None
                and m.entity_class
                and m.score >= threshold
                and norm_label(m.text) not in known
                and not self._vague(ctx, m)
            ):
                out.append(
                    Occurrence(
                        kind="term",
                        label=m.text,
                        parent=m.entity_class,
                        method="nlp_named_entity",
                        score=m.score,
                        evidence=self._ev(ctx, m.start, m.end, m.page),
                    )
                )
        return out

    @staticmethod
    def _vague(ctx: Context, m: Mention) -> bool:
        """Only general nouns ("box", "step"): lower-case words all in the pack's lists."""
        sent = ctx.sentence_of(m.start)
        pack = get_pack(sent.language if sent else ctx.language)
        words = m.text.split()
        vague = pack.generic_nouns | pack.generic_modifiers
        return bool(words) and all(
            w.islower() and (w in vague or w.rstrip("s") in vague) for w in words
        )

    def _surface_forms(self, ctx: Context, known: set[str]) -> list[Occurrence]:
        out: list[Occurrence] = []
        for m in ctx.mentions:
            if (
                m.iri
                and m.link_method in ("fuzzy", "embedding")
                and (m.link_score or 0) >= 0.9
                and norm_label(m.text) not in known
            ):
                out.append(
                    Occurrence(
                        kind="synonym",
                        label=m.text,
                        concept=m.iri,
                        method="nlp_named_entity",
                        score=float(m.link_score or 0),
                        evidence=self._ev(ctx, m.start, m.end, m.page),
                    )
                )
        return out

    # ------------------------------------------------------------------ associations

    def _cooccurrence(
        self, ctx: Context, sent: Sentence, mentions: list[Mention], out: list[Occurrence]
    ) -> None:
        iris = sorted({m.iri for m in mentions if m.iri})
        counts: Counter[str] = ctx.stats.setdefault("concept_sentences", Counter())
        counts.update(iris)
        ctx.stats["sentences_with_concepts"] = ctx.stats.get("sentences_with_concepts", 0) + (
            1 if iris else 0
        )
        for a, b in combinations(iris, 2):
            out.append(
                Occurrence(
                    kind="related",
                    label="",
                    concept=a,
                    other=b,
                    method="nlp_relation",
                    score=0.0,
                    evidence=self._ev(ctx, sent.start, sent.end, sent.page),
                )
            )

    # ------------------------------------------------------------------ definitions

    def _definitional(self, ctx: Context, occ: list[Occurrence]) -> list[Occurrence]:
        """A "Y is a ..." passage marks the term Y as defined in text (FR-CAN-05)."""
        defined = {norm_label(o.label) for o in occ if o.definitional}
        for o in occ:
            if o.kind == "term" and norm_label(o.label) in defined:
                o.definitional = True
        for o in [x for x in occ if x.kind == "broader" and x.definitional and not x.concept]:
            occ.append(
                o.model_copy(
                    update={"kind": "term", "method": "nlp_pattern", "score": max(o.score, 0.5)}
                )
            )
        return occ
