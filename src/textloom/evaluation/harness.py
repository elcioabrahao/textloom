"""Benchmark harness: four systems on the same sentences (FR-EVAL-01..03, FR-EVAL-06).

Systems (docs/benchmarks/README.md):

- ``rules``: spaCy NER typed by label words, ontology labels, values and dependency-free cue
  rules, then validation. No learned extraction model beyond spaCy.
- ``hybrid``: the ``balanced`` preset (GLiNER mentions, GLiNER-relex, linking, validation).
- ``hybrid+adjudicator``: ``balanced+adjudicator``; the adjudicator (TypeSafe Jev or the
  generative model) only chooses among candidates.
- ``llm-only``: a generative model (OpenRouter, default DeepSeek V4 Flash) extracts triples
  with the ontology and two training examples in the prompt (Text2KGBench's baseline method),
  with a strict JSON schema; no validation.

Every benchmark ontology goes through the normal profile compiler. Predicted triples are the
non-rejected facts (class assertions excluded), written as surface subject, relation label,
surface object.
"""

from __future__ import annotations

import hashlib
import re
import statistics
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from textloom.config import LicencePolicy
from textloom.evaluation.analysis import Analysis, analyse, analysis_markdown, relation_kinds
from textloom.evaluation.funnel import STAGES, funnel
from textloom.evaluation.metrics import OntologyScore, Triple, global_average, score_sentence
from textloom.evaluation.text2kgbench import Item, Ontology, base_iri, iter_items, to_turtle
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import OntologyBundle
from textloom.ontology.profile import Profile
from textloom.pipeline.presets import PRESETS
from textloom.pipeline.runtime import ModelLoader, Pipeline
from textloom.stages.parse_text import parse_text

SYSTEMS = (
    "rules",
    "hybrid",
    "hybrid-soft",
    "hybrid-en-names",
    "hybrid+adjudicator",
    "hybrid+adj-typed",
    "hybrid-soft+adj-typed",
    "llm-only",
)
# Variants of a preset: (preset, option overrides). ADR 0022 (soft), ADR 0024 (typed pairs).
_VARIANTS: dict[str, tuple[str, dict[str, Any]]] = {
    "hybrid": ("balanced", {}),
    "hybrid-soft": ("balanced", {"domain_range": "soft"}),
    # ADR 0028: zero-shot models get the ontology's English names whatever the text language.
    "hybrid-en-names": ("balanced", {"label_language": "english"}),
    "hybrid+adjudicator": ("balanced+adjudicator", {}),
    "hybrid+adj-typed": ("balanced+adjudicator", {"adjudicate_pairs": "typed"}),
    "hybrid-soft+adj-typed": (
        "balanced+adjudicator",
        {"adjudicate_pairs": "typed", "domain_range": "soft"},
    ),
}


def needs_llm(system: str) -> bool:
    """llm-only, and every system whose preset runs the adjudicator."""
    if system in _VARIANTS:
        return "adjudicator" in PRESETS[_VARIANTS[system][0]].stages
    return system == "llm-only"


# USD per million tokens (input, output) when the API does not report the cost itself.
# TypeSafe Jev: $0.042 per million input tokens, output free (docs.typesafe.ai/models,
# read 2026-11-29). OpenRouter reports the cost of each call (usage.cost).
PRICES = {"~typesafe/jev-latest": (0.042, 0.0), "jev-latest": (0.042, 0.0)}

_RULES = {
    "stages": [
        "linguistic",
        "mentions_lexical",
        "mentions_ner",
        "linking",
        "values",
        "relations",
        "validation",
    ],
    "thresholds": {"review_below": 0.0},
    "options": {"relation_extractors": ["rules"], "relation_window": 0},
}


def system_spec(system: str) -> dict[str, Any]:
    if system == "rules":
        return _RULES
    preset, overrides = _VARIANTS[system]
    p = PRESETS[preset]
    # Candidates do not affect extraction metrics: leave them out so runs stay comparable.
    stages = [s for s in p.stages if s != "candidates"]
    return {"stages": stages, "thresholds": p.thresholds, "options": {**p.options, **overrides}}


def config_hash(system: str) -> str:
    """Matches ``PipelineConfig.config_hash()`` for preset-based systems (guide signal G14)."""
    if system in _VARIANTS:
        preset, overrides = _VARIANTS[system]
        return PRESETS[preset].config_hash({"options": overrides} if overrides else None)
    return hashlib.sha256(f"{system}:{sorted(_RULES.items())}".encode()).hexdigest()


@dataclass
class SystemResult:
    system: str
    per_ontology: list[OntologyScore]
    seconds: list[float]
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    served_by: dict[str, int] = field(default_factory=dict[str, int])
    model: str | None = None
    predictions: dict[str, list[Triple]] = field(default_factory=dict[str, list[Triple]])
    # Pipeline systems only: the stage that lost each gold triple, by property kind and "all".
    funnel: dict[str, Counter[str]] = field(default_factory=dict[str, Counter[str]])
    # Pipeline systems: predicted triples whose fact breaks domain/range (soft mode only).
    out_of_bounds: int = 0
    predicted_total: int = 0

    def summary(self) -> dict[str, Any]:
        g = global_average(self.per_ontology)
        n = sum(o.sentences for o in self.per_ontology)
        lat = sorted(self.seconds)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else 0.0
        usd: float | None = None
        if self.cost_usd > 0:
            usd = self.cost_usd
        elif self.model in PRICES:
            pin, pout = PRICES[self.model]
            usd = (self.input_tokens * pin + self.output_tokens * pout) / 1e6
        return {
            **g,
            "sentences": n,
            "cpu_seconds_per_1000": round(sum(self.seconds) / max(n, 1) * 1000, 2),
            "p95_seconds": round(p95, 4),
            "llm_tokens": {"input": self.input_tokens, "output": self.output_tokens},
            "llm_usd_per_1000": round(usd / max(n, 1) * 1000, 4) if usd is not None else None,
            "model": self.model,
            "served_by": dict(self.served_by),
            "domain_range_violations": (
                round(self.out_of_bounds / self.predicted_total, 4)
                if self.predicted_total and self.system != "llm-only"
                else (0.0 if self.system != "llm-only" else None)
            ),
        }


_UNIT_TAIL = re.compile(r"^\s*([-+]?[\d.,/ ]+\d)\b.*$")


_WHOLE_LITERALS = ("#date", "#dateTime", "#gYear", "#gYearMonth")


def surface_object(fact: Any) -> str:
    if fact.object_is_literal and str(fact.datatype or "").endswith(_WHOLE_LITERALS):
        return str(fact.object)  # the normalised date, not the first number of the text
    if fact.object_is_literal:
        text = fact.object_label.strip().strip('"')
        m = _UNIT_TAIL.match(text)
        return m.group(1).strip() if m and fact.datatype and "string" not in fact.datatype else text
    return fact.object_label


def profile_for(onto: Ontology) -> Profile:
    bundle = OntologyBundle(
        source_name=onto.id,
        kind="file",
        locator=f"text2kgbench:{onto.id}",
        release=None,
        ontology_bytes=to_turtle(onto),
        ontology_format="turtle",
    )
    return compile_profile(bundle)


def pipeline_runner(system: str, loader: ModelLoader, provider: Any = None) -> Any:
    """A whole-document runner for the format-loss test: ``doc -> (facts, sentence spans)``."""
    spec = system_spec(system)
    options = dict(spec["options"])
    if provider is not None:
        options["provider"] = provider
    pipe = Pipeline.build(spec["stages"], spec["thresholds"], loader, options)
    profiles: dict[str, Profile] = {}

    def run(item: Item) -> Any:
        if item.ontology.id not in profiles:
            profiles[item.ontology.id] = profile_for(item.ontology)
        profile = profiles[item.ontology.id]

        def runner(doc: Any) -> tuple[list[Any], dict[int, tuple[int, int]]]:
            ctx = pipe.run(doc, profile, base_iri(item.ontology.id) + "entity/")
            return list(ctx.facts), {s.index: (s.start, s.end) for s in ctx.sentences}

        return runner

    return run


def run_pipeline_system(
    system: str,
    items: list[Item],
    loader: ModelLoader,
    provider: Any = None,
    progress: Callable[[str], None] | None = None,
) -> SystemResult:
    spec = system_spec(system)
    options = dict(spec["options"])
    if provider is not None:
        options["provider"] = provider
    pipe = Pipeline.build(spec["stages"], spec["thresholds"], loader, options)
    result = SystemResult(
        system=system, per_ontology=[], seconds=[], model=getattr(provider, "model", None)
    )
    if items and items[0].sentences:  # warm-up: load models outside the timings
        warm = items[0].sentences[0].text.encode("utf-8")
        pipe.run(
            parse_text(warm, uri="warmup", sha256="0", media_type="text/plain"),
            profile_for(items[0].ontology),
            "urn:warmup:",
        )
    for item in items:
        profile = profile_for(item.ontology)
        prefix = base_iri(item.ontology.id) + "prop/"
        labels = [c["label"] for c in item.ontology.concepts]
        kinds = relation_kinds([item])
        score = OntologyScore(ontology=item.ontology.id, sentences=len(item.sentences))
        for sent in item.sentences:
            data = sent.text.encode("utf-8")
            doc = parse_text(
                data,
                uri=f"text2kgbench:{sent.id}",
                sha256=hashlib.sha256(data).hexdigest(),
                media_type="text/plain",
            )
            # Text2KGBench is English: the document and each of its units (ADR 0028).
            doc = doc.model_copy(
                update={
                    "language": "en",
                    "units": [u.model_copy(update={"language": "en"}) for u in doc.units],
                }
            )
            t0 = time.perf_counter()
            ctx = pipe.run(doc, profile, base_iri(item.ontology.id) + "entity/")
            result.seconds.append(time.perf_counter() - t0)
            kept = [f for f in ctx.facts if f.status != "rejected" and f.kind != "class_assertion"]
            triples = [
                (f.subject_label, f.predicate.removeprefix(prefix), surface_object(f)) for f in kept
            ]
            result.predicted_total += len(kept)
            result.out_of_bounds += sum(
                1 for f in kept if (f.violated_rule or "").startswith(("domain:", "range:"))
            )
            result.predictions[sent.id] = triples
            for gold, stage in zip(
                sent.triples, funnel(ctx, sent.triples, prefix, triples), strict=True
            ):
                for key in ("all", kinds.get(gold[1].replace("_", " "), "object")):
                    result.funnel.setdefault(key, Counter())[stage] += 1
            score.scores.append(
                score_sentence(
                    sent.triples, triples, sent.text, item.ontology.relation_labels, labels
                )
            )
        result.per_ontology.append(score)
        if progress:
            progress(f"{system} {item.ontology.id}: f1={score.average()['f1']:.3f}")
    if provider is not None:
        _copy_usage(result, provider)
    return result


def _copy_usage(result: SystemResult, provider: Any) -> None:
    result.input_tokens = provider.usage.input_tokens
    result.output_tokens = provider.usage.output_tokens
    result.cost_usd = provider.usage.cost_usd
    result.served_by = dict(provider.usage.served_by)


def llm_instructions(onto: Ontology) -> str:
    concepts = ", ".join(sorted({c["label"] for c in onto.concepts}))
    rels = "; ".join(
        f"{r['label']} ({r['domain'] or 'any'} -> {r['range'] or 'any'})" for r in onto.relations
    )
    return (
        "Extract knowledge-graph triples from the passage using only this ontology.\n"
        f"Concepts: {concepts}.\nRelations (domain -> range): {rels}.\n"
        "Return every triple the passage states: subject and object as they appear in the "
        "text, relation exactly as one of the relation labels. Follow the examples."
    )


def run_llm_only(
    items: list[Item], provider: Any, progress: Callable[[str], None] | None = None
) -> SystemResult:
    result = SystemResult(system="llm-only", per_ontology=[], seconds=[], model=provider.model)
    for item in items:
        labels = [c["label"] for c in item.ontology.concepts]
        instructions = llm_instructions(item.ontology)
        score = OntologyScore(ontology=item.ontology.id, sentences=len(item.sentences))
        for sent in item.sentences:
            t0 = time.perf_counter()
            triples = [
                (t.subject, t.relation, t.object)
                for t in provider.extract(sent.text, instructions, item.examples)
            ]
            result.seconds.append(time.perf_counter() - t0)
            result.predictions[sent.id] = triples
            score.scores.append(
                score_sentence(
                    sent.triples, triples, sent.text, item.ontology.relation_labels, labels
                )
            )
        result.per_ontology.append(score)
        if progress:
            progress(f"llm-only {item.ontology.id}: f1={score.average()['f1']:.3f}")
    _copy_usage(result, provider)
    return result


@dataclass
class BenchmarkRunResult:
    subset: str
    dataset_commit: str
    runs: dict[str, list[dict[str, Any]]]
    # First run of each system: relation analysis and the raw predictions (M3 item 1).
    analyses: dict[str, Analysis] = field(default_factory=dict[str, Analysis])
    predictions: dict[str, dict[str, list[Triple]]] = field(
        default_factory=dict[str, dict[str, list[Triple]]]
    )
    funnels: dict[str, dict[str, Counter[str]]] = field(
        default_factory=dict[str, dict[str, Counter[str]]]
    )

    @property
    def focus(self) -> str | None:
        """The system the loss report is about: ``hybrid`` when it ran, else the first."""
        if "hybrid" in self.analyses:
            return "hybrid"
        return next(iter(self.analyses), None)

    def table(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for system, runs in self.runs.items():
            first = dict(runs[0])
            f1s = [r["f1"] for r in runs]
            first["f1_stdev"] = round(statistics.pstdev(f1s), 4) if len(f1s) > 1 else 0.0
            first["runs"] = len(runs)
            first["f1"] = round(statistics.mean(f1s), 4)
            out[system] = first
        return out


def run_benchmark(
    root: Path,
    *,
    subset: str,
    systems: list[str],
    runs: int,
    model_cache: Path,
    policy: LicencePolicy | None = None,
    provider_factory: Callable[[str], Any] | None = None,
    progress: Callable[[str], None] | None = None,
) -> BenchmarkRunResult:
    items = list(iter_items(root, subset))
    loader = ModelLoader(policy or LicencePolicy(), model_cache)
    results: dict[str, list[dict[str, Any]]] = {}
    analyses: dict[str, Analysis] = {}
    predictions: dict[str, dict[str, list[Triple]]] = {}
    funnels: dict[str, dict[str, Counter[str]]] = {}
    for system in systems:
        llm = needs_llm(system)
        deterministic = not llm
        n = 1 if deterministic else runs
        for _ in range(n):
            provider = provider_factory(system) if llm and provider_factory else None
            if llm and provider is None:
                raise ValueError(f"system {system} needs an LLM provider")
            if system == "llm-only":
                res = run_llm_only(items, provider, progress)
            else:
                res = run_pipeline_system(system, items, loader, provider, progress)
            results.setdefault(system, []).append(res.summary())
            if system not in analyses:
                analyses[system] = analyse(items, res.predictions)
                predictions[system] = res.predictions
                if res.funnel:
                    funnels[system] = res.funnel
    commit = root.name if root.name != "data" else root.parent.name
    return BenchmarkRunResult(
        subset=subset,
        dataset_commit=commit,
        runs=results,
        analyses=analyses,
        predictions=predictions,
        funnels=funnels,
    )


def report_markdown(
    res: BenchmarkRunResult, version: str, models: list[dict[str, Any]], samples: bool = False
) -> str:
    t = res.table()
    lines = [
        f"# Text2KGBench — subset `{res.subset}` — Textloom {version}",
        "",
        f"- Dataset: Text2KGBench commit `{res.dataset_commit}` (Wikidata-TekGen and "
        "DBpedia-WebNLG test sets). DBpedia-WebNLG derives from WebNLG 3.0 (CC BY-NC-SA 4.0, "
        "non-commercial); TekGen from CC BY-SA 2.0. Data not redistributed (ADR 0012).",
        "- Metrics: re-implementation of Text2KGBench `run_eval.py` (ADR 0013). Averages per "
        "ontology, then the mean over ontologies.",
        "- Hardware: CPU only (Apple silicon laptop). Seconds are wall-clock per sentence and "
        "include network latency for the systems that call a hosted model. LLM cost is the "
        "cost OpenRouter reports per call (`usage.cost`), or the provider's published price "
        "(Jev: US$0.042 per million input tokens, output free).",
        "- Conformance is Text2KGBench's (the relation is in the ontology). Domain/range "
        "violations: share of a pipeline system's triples whose fact breaks the property's "
        "domain or range (only the soft-mode systems keep such facts, as `needs_review`; "
        "ADR 0022); "
        "llm-only output carries no types, so it is not measured.",
        "- `llm-only` uses a strict JSON schema; the Jev adjudicator returns typed answers "
        "(a Noul gate plus a Choice over the extractors' candidates).",
        "",
        "| System | P | R | F1 | F1 stdev (runs) | Conformance | Domain/range viol. "
        "| Subj. halluc. | Obj. halluc. | Seconds / 1000 sent. | p95 s / sent. "
        "| LLM $ / 1000 sent. |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for system in SYSTEMS:
        if system not in t:
            continue
        r = t[system]
        usd = "—" if r["llm_usd_per_1000"] is None else f"{r['llm_usd_per_1000']:.4f}"
        dr = r.get("domain_range_violations")
        drs = "not measured" if dr is None else f"{dr:.3f}"
        lines.append(
            f"| {system} | {r['p']:.3f} | {r['r']:.3f} | {r['f1']:.3f} | "
            f"{r['f1_stdev']:.3f} ({r['runs']}) | {r['oc']:.3f} | {drs} | {r['sh']:.3f} | "
            f"{r['oh']:.3f} | {r['cpu_seconds_per_1000']} | {r['p95_seconds']} | {usd} |"
        )
    llm = sorted(
        f"{s}: `{r['model']}` (served by {', '.join(sorted(r.get('served_by') or {})) or 'n/a'})"
        for s, r in t.items()
        if r.get("model")
    )
    lines += ["", "## Configuration", ""]
    lines += [f"- {s}: `{system_spec(s)['stages']}`" for s in t if s != "llm-only"]
    for line in llm:
        lines.append(f"- Model for {line}.")
    lines += ["", "## Models", ""]
    lines += [f"- {m['hub_id']} @ `{m['revision'][:12]}` — {m['licence']}" for m in models]
    md = "\n".join(lines) + "\n"
    if res.analyses and res.focus:
        md += "\n" + analysis_markdown(res.analyses, focus=res.focus, samples=samples)
    if res.funnels:
        md += "\n" + funnel_markdown(res.funnels)
    return md


def funnel_markdown(funnels: dict[str, dict[str, Counter[str]]]) -> str:
    """Where pipeline systems lose gold triples, stage by stage (M3 item 2)."""
    lines = [
        "## Pipeline funnel",
        "",
        "The first stage that lost each gold triple (spans matched loosely, relations "
        "exactly; see `evaluation/funnel.py`).",
        "",
        "| System | Kind | Gold | " + " | ".join(STAGES) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in STAGES) + " |",
    ]
    for system, by_kind in funnels.items():
        for kind in ("all", "object", "datatype"):
            c = by_kind.get(kind)
            if not c:
                continue
            total = sum(c.values())
            cells = " | ".join(f"{c.get(st, 0)} ({c.get(st, 0) / total:.0%})" for st in STAGES)
            lines.append(f"| {system} | {kind} | {total} | {cells} |")
    return "\n".join(lines) + "\n"
