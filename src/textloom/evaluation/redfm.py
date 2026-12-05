"""Multilingual benchmark on RED^fm and SRED^fm (FR-EVAL-01, FR-EXT-11, FR-ONT-06; ADR 0028).

Passages are natively written Wikipedia text, never translations. Languages:

- **gold** (RED^fm, human-revised triples): ar, de, en, es, fr, it, zh;
- **silver** (automatic triples, reported without a quality target): ru, hi (SRED^fm, only
  the 32 RED^fm relations) and uk (built by ``scripts/build_uk_silver.py`` with the same
  method).

One ontology serves every language (``benchmarks/ontologies/redfm-wikidata.ttl``: RED^fm's
32 Wikidata properties, Wikidata labels in ten languages). ``labels`` selects which labels the
ontology keeps, so the same text is measured with an English-only ontology (``en``), with
labels in the passage's language too (``native``), or with every language (``all``, what a
multilingual ontology gives a real workspace).

**Metric.** Per passage, as Text2KGBench (ADR 0013): predictions whose relation is not a gold
relation of the passage are ignored (RED^fm triples are not exhaustive); P, R and F1 per
passage, averaged per language. Arguments are matched without language-specific rules, the
same way for every system: casefold, Unicode NFKC, punctuation and spaces removed; a predicted
argument matches a gold one when equal to its surface form or to the text at its offsets, or
when one contains the other and the shorter is at least half the longer. A date object matches
when the prediction contains the gold year. Each gold triple is matched at most once.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rdflib import RDFS, Graph, Literal

from textloom.evaluation.harness import SystemResult, surface_object, system_spec
from textloom.evaluation.metrics import OntologyScore, SentenceScore
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import OntologyBundle
from textloom.ontology.profile import Profile
from textloom.pipeline.runtime import ModelLoader, Pipeline
from textloom.stages.parse_text import parse_text

GOLD_LANGUAGES = ("ar", "de", "en", "es", "fr", "it", "zh")
SILVER_LANGUAGES = ("ru", "hi", "uk")
LANGUAGES = GOLD_LANGUAGES + SILVER_LANGUAGES
LABEL_MODES = ("en", "native", "all")
ONTOLOGY = Path(__file__).resolve().parents[3] / "benchmarks" / "ontologies" / "redfm-wikidata.ttl"
BASE = "https://textloom.invalid/redfm/"
PROP = BASE + "prop/"
CI_PER_LANGUAGE = 40
FULL_SILVER_CAP = 400


@dataclass(frozen=True)
class Arg:
    surface: str
    start: int | None
    end: int | None
    type: str
    literal: str | None = None  # gold date or number, e.g. "1999-10-01T00:00:00Z"


@dataclass(frozen=True)
class GoldTriple:
    subject: Arg
    pid: str
    object: Arg


@dataclass(frozen=True)
class Passage:
    id: str
    language: str
    text: str
    triples: list[GoldTriple]


def _arg(raw: dict[str, Any]) -> Arg:
    bounds = raw.get("boundaries") or [None, None]
    uri = str(raw.get("uri") or "")
    literal = uri.split("^^", 1)[0] if "^^" in uri else None
    return Arg(str(raw["surfaceform"]), bounds[0], bounds[1], str(raw.get("type", "")), literal)


def ontology_pids(path: Path = ONTOLOGY) -> list[str]:
    g = Graph()
    g.parse(path, format="turtle")
    return sorted(
        {str(s).removeprefix(PROP) for s in g.subjects() if str(s).startswith(PROP)},
        key=lambda p: int(p[1:]),
    )


def load_passages(path: Path, language: str, pids: Iterable[str]) -> list[Passage]:
    """Passages with at least one triple of the benchmark's relations, in file order."""
    keep = set(pids)
    out: list[Passage] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            triples = [
                GoldTriple(_arg(r["subject"]), str(r["predicate"]["uri"]), _arg(r["object"]))
                for r in row["relations"]
                if r["predicate"]["uri"] in keep
            ]
            if triples:
                out.append(Passage(f"{language}:{row['docid']}", language, row["text"], triples))
    return out


def load_language(root: Path, language: str, subset: str, pids: Iterable[str]) -> list[Passage]:
    passages = load_passages(root / f"test.{language}.jsonl", language, pids)
    if subset == "ci":
        return passages[:CI_PER_LANGUAGE]
    if language in SILVER_LANGUAGES:
        return passages[:FULL_SILVER_CAP]
    return passages


# ------------------------------------------------------------------------- ontology / profile


def ontology_bytes(mode: str, language: str, path: Path = ONTOLOGY) -> bytes:
    """The benchmark ontology with labels in English only, English plus ``language``, or all."""
    if mode not in LABEL_MODES:
        raise ValueError(f"labels must be one of {LABEL_MODES}")
    g = Graph()
    g.parse(path, format="turtle")
    if mode != "all":
        keep = {"en"} if mode == "en" else {"en", language}
        for s, p, o in list(g):
            if isinstance(o, Literal) and o.language and o.language not in keep:
                g.remove((s, p, o))
    return g.serialize(format="turtle").encode("utf-8")


def profile_for(mode: str, language: str) -> Profile:
    bundle = OntologyBundle(
        source_name=f"redfm-{mode}-{language}",
        kind="file",
        locator=f"redfm:{mode}:{language}",
        release=None,
        ontology_bytes=ontology_bytes(mode, language),
        ontology_format="turtle",
    )
    return compile_profile(bundle)


def relation_labels() -> dict[str, str]:
    """PID -> English label, for the llm-only prompt and reports."""
    g = Graph()
    g.parse(ONTOLOGY, format="turtle")
    out: dict[str, str] = {}
    for s, o in g.subject_objects(RDFS.label):
        if str(s).startswith(PROP) and isinstance(o, Literal) and o.language == "en":
            out[str(s).removeprefix(PROP)] = str(o)
    return out


# ------------------------------------------------------------------------------------ metric

_DROP = re.compile(r"[\W_]+", re.UNICODE)
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")


def norm(text: str) -> str:
    return _DROP.sub("", unicodedata.normalize("NFKC", text).casefold())


def arg_matches(pred: str, gold: Arg, text: str) -> bool:
    p = norm(pred)
    if not p:
        return False
    if gold.type == "DATE" and gold.literal:
        m = _YEAR.search(gold.literal)
        return bool(m and m.group(1) in pred)
    forms = {norm(gold.surface)}
    if gold.start is not None and gold.end is not None:
        forms.add(norm(text[gold.start : gold.end]))
    for g in forms:
        if not g:
            continue
        if p == g:
            return True
        short, long_ = (p, g) if len(p) <= len(g) else (g, p)
        if short in long_ and len(short) * 2 >= len(long_):
            return True
    return False


Pred = tuple[str, str, str]  # (subject surface, PID, object surface)


def score_passage(passage: Passage, predicted: Sequence[Pred], ontology: set[str]) -> SentenceScore:
    gold_rels = {t.pid for t in passage.triples}
    scored = list(dict.fromkeys(p for p in predicted if p[1] in gold_rels))
    used: set[int] = set()
    correct = 0
    for s, pid, o in scored:
        for i, g in enumerate(passage.triples):
            if i in used or g.pid != pid:
                continue
            if arg_matches(s, g.subject, passage.text) and arg_matches(o, g.object, passage.text):
                used.add(i)
                correct += 1
                break
    p = correct / len(scored) if scored else 0.0
    r = correct / len(passage.triples)
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    if not predicted:
        return SentenceScore(p, r, f1, 1.0, 0.0, 0.0)
    oc = sum(1 for t in predicted if t[1] in ontology) / len(predicted)
    text = norm(passage.text)
    sh = sum(1 for t in predicted if norm(t[0]) not in text) / len(predicted)
    oh = sum(1 for t in predicted if norm(t[2]) not in text) / len(predicted)
    return SentenceScore(p, r, f1, oc, sh, oh)


# ------------------------------------------------------------------------------------ systems


@dataclass
class LanguageResult:
    system: str
    labels: str
    language: str
    result: SystemResult
    detected: Counter[str] = field(default_factory=Counter[str])  # detected language codes
    modes: Counter[str] = field(default_factory=Counter[str])  # pack / fallback

    def row(self) -> dict[str, Any]:
        s = self.result.summary()
        n = sum(self.detected.values())
        return {
            "system": self.system,
            "labels": self.labels,
            "language": self.language,
            "tier": "gold" if self.language in GOLD_LANGUAGES else "silver",
            "passages": s["sentences"],
            "p": s["p"],
            "r": s["r"],
            "f1": s["f1"],
            "oc": s["oc"],
            "detected_ok": round(self.detected.get(self.language, 0) / n, 4) if n else None,
            "detected": dict(self.detected),
            "fallback_share": round(self.modes.get("fallback", 0) / n, 4) if n else None,
            "seconds_per_1000": s["cpu_seconds_per_1000"],
            "llm_usd_per_1000": s["llm_usd_per_1000"],
        }


def run_pipeline_language(
    system: str,
    labels: str,
    language: str,
    passages: list[Passage],
    loader: ModelLoader,
    pipe: Pipeline | None = None,
) -> LanguageResult:
    spec = system_spec(system)
    pipe = pipe or Pipeline.build(spec["stages"], spec["thresholds"], loader, spec["options"])
    profile = profile_for(labels, language)
    pids = set(ontology_pids())
    res = SystemResult(system=system, per_ontology=[], seconds=[])
    out = LanguageResult(system, labels, language, res)
    score = OntologyScore(ontology=language, sentences=len(passages))
    for passage in passages:
        data = passage.text.encode("utf-8")
        doc = parse_text(
            data,
            uri=f"redfm:{passage.id}",
            sha256=hashlib.sha256(data).hexdigest(),
            media_type="text/plain",
        )
        out.detected[doc.language or "none"] += 1
        t0 = time.perf_counter()
        ctx = pipe.run(doc, profile, BASE + "entity/")
        res.seconds.append(time.perf_counter() - t0)
        out.modes[str(ctx.stats.get("language_mode", "pack"))] += 1
        kept = [f for f in ctx.facts if f.status != "rejected" and f.kind != "class_assertion"]
        preds = [(f.subject_label, f.predicate.removeprefix(PROP), surface_object(f)) for f in kept]
        res.predictions[passage.id] = preds
        score.scores.append(score_passage(passage, preds, pids))
    res.per_ontology.append(score)
    return out


def llm_instructions(labels: dict[str, str]) -> str:
    rels = "; ".join(f"{label}" for _, label in sorted(labels.items()))
    return (
        "Extract knowledge-graph triples from the passage using only these relations "
        f"(Wikidata properties): {rels}.\n"
        "The passage may be in any language. Return every triple the passage states: subject "
        "and object exactly as they appear in the passage (same language and script), relation "
        "exactly as one of the relation labels above. Follow the examples."
    )


def llm_examples(
    root: Path, language: str, pids: Iterable[str], n: int = 2
) -> list[dict[str, Any]]:
    labels = relation_labels()
    out: list[dict[str, Any]] = []
    path = root / f"dev.{language}.jsonl"
    if not path.exists():  # the Ukrainian silver set has no dev split: English examples
        path = root / "dev.en.jsonl"
    for p in load_passages(path, language, pids)[:n]:
        out.append(
            {
                "sentence": p.text,
                "triples": [
                    {
                        "subject": t.subject.surface,
                        "relation": labels[t.pid],
                        "object": t.object.surface,
                    }
                    for t in p.triples
                ],
            }
        )
    return out


def run_llm_language(
    language: str, passages: list[Passage], provider: Any, examples: list[dict[str, Any]]
) -> LanguageResult:
    labels = relation_labels()
    by_label = {v.casefold(): k for k, v in labels.items()}
    instructions = llm_instructions(labels)
    pids = set(labels)
    res = SystemResult(system="llm-only", per_ontology=[], seconds=[], model=provider.model)
    out = LanguageResult("llm-only", "en", language, res)
    score = OntologyScore(ontology=language, sentences=len(passages))
    for passage in passages:
        t0 = time.perf_counter()
        triples = provider.extract(passage.text, instructions, examples)
        res.seconds.append(time.perf_counter() - t0)
        preds: list[Pred] = [
            (
                str(t.subject),
                by_label.get(str(t.relation).casefold(), str(t.relation)),
                str(t.object),
            )
            for t in triples
        ]
        res.predictions[passage.id] = preds
        score.scores.append(score_passage(passage, preds, pids))
    res.per_ontology.append(score)
    res.input_tokens = provider.usage.input_tokens
    res.output_tokens = provider.usage.output_tokens
    res.cost_usd = provider.usage.cost_usd
    return out


def run_redfm(
    root: Path,
    *,
    subset: str,
    systems: list[str],
    languages: list[str],
    label_modes: list[str],
    loader: ModelLoader,
    provider_factory: Callable[[str], Any] | None = None,
    progress: Callable[[str], None] | None = None,
) -> list[LanguageResult]:
    pids = ontology_pids()
    data = {lang: load_language(root, lang, subset, pids) for lang in languages}
    results: list[LanguageResult] = []
    for system in systems:
        if system == "llm-only":
            if provider_factory is None:
                raise ValueError("llm-only needs an LLM provider")
            for lang in languages:
                provider = provider_factory(system)
                r = run_llm_language(lang, data[lang], provider, llm_examples(root, lang, pids))
                results.append(r)
                if progress:
                    progress(f"llm-only {lang}: f1={r.row()['f1']:.3f}")
            continue
        spec = system_spec(system)
        pipe = Pipeline.build(spec["stages"], spec["thresholds"], loader, spec["options"])
        for mode in label_modes:
            for lang in languages:
                r = run_pipeline_language(system, mode, lang, data[lang], loader, pipe)
                results.append(r)
                if progress:
                    progress(f"{system} labels={mode} {lang}: f1={r.row()['f1']:.3f}")
    return results


def report_markdown(results: list[LanguageResult], version: str, subset: str, source: str) -> str:
    rows = [r.row() for r in results]
    langs = [lang for lang in LANGUAGES if any(r["language"] == lang for r in rows)]
    configs = list(dict.fromkeys((r["system"], r["labels"]) for r in rows))
    lines = [
        f"# RED^fm multilingual — subset `{subset}` — Textloom {version}",
        "",
        f"- Data: {source}. Natively written Wikipedia passages; RED^fm (CC BY-SA 4.0, "
        "human-revised triples) for ar, de, en, es, fr, it, zh; **silver** (automatic triples, "
        "no quality target) for ru, hi (SRED^fm) and uk (built from Wikipedia and Wikidata). "
        "Data not redistributed (ADR 0012).",
        "- Ontology: `benchmarks/ontologies/redfm-wikidata.ttl` (32 Wikidata properties, "
        "Wikidata labels). Labels `en`: English only; `native`: English and the passage's "
        "language; `all`: every language.",
        "- Metric: per-passage P/R/F1 over the passage's gold relations, language-agnostic "
        "argument matching (see `evaluation/redfm.py`), averaged per language. Detection: "
        "share of passages whose detected language is the true one.",
        "",
        "## F1 by language",
        "",
        "| System | Labels | " + " | ".join(langs) + " | Gold mean | Silver mean |",
        "| --- | --- | " + " | ".join("---" for _ in langs) + " | --- | --- |",
    ]
    for system, mode in configs:
        by = {r["language"]: r for r in rows if r["system"] == system and r["labels"] == mode}
        cells = [f"{by[lang]['f1']:.3f}" if lang in by else "—" for lang in langs]
        gold = [by[lang]["f1"] for lang in GOLD_LANGUAGES if lang in by]
        silver = [by[lang]["f1"] for lang in SILVER_LANGUAGES if lang in by]
        gm = f"{sum(gold) / len(gold):.3f}" if gold else "—"
        sm = f"{sum(silver) / len(silver):.3f}" if silver else "—"
        lines.append(f"| {system} | {mode} | " + " | ".join(cells) + f" | {gm} | {sm} |")
    lines += [
        "",
        "## Details",
        "",
        "| System | Labels | Language | Tier | Passages | P | R | F1 | Detected ok | Fallback "
        "| s / 1000 | LLM $ / 1000 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        det = "—" if r["detected_ok"] is None else f"{r['detected_ok']:.2f}"
        fb = "—" if r["fallback_share"] is None else f"{r['fallback_share']:.2f}"
        usd = "—" if r["llm_usd_per_1000"] is None else f"{r['llm_usd_per_1000']:.4f}"
        lines.append(
            f"| {r['system']} | {r['labels']} | {r['language']} | {r['tier']} | {r['passages']} "
            f"| {r['p']:.3f} | {r['r']:.3f} | {r['f1']:.3f} | {det} | {fb} "
            f"| {r['seconds_per_1000']} | {usd} |"
        )
    return "\n".join(lines) + "\n"
