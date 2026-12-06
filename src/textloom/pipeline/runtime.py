"""Pipeline runtime: context, stage protocol, model loading, runner (FR-EXT-01, FR-EXT-09).

Stages are classes registered under the ``textloom.stages`` entry point. A pipeline is the
list of stage names of a preset (or a benchmark system) plus thresholds. Every model a stage
loads goes through :class:`ModelLoader`, which checks the licence policy and pins the
revision from the model registry (FR-LIC-01, FR-LIC-02). Heavy imports happen inside stages,
so importing this module never loads torch.
"""

from __future__ import annotations

import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, ClassVar, Protocol

from textloom import tracing
from textloom.config import LicencePolicy
from textloom.documents import ParsedDocument
from textloom.errors import NotFoundError, UpstreamUnavailableError, ValidationError
from textloom.languages import get_pack
from textloom.models_registry import HUB_FILES, ModelEntry, pin_main_ref, require_model
from textloom.ontology.profile import Profile
from textloom.pipeline.model import Fact, Mention, Sentence, ValueMention


@dataclass
class RelationCandidate:
    subject: Mention
    predicate: str
    object: Mention | ValueMention
    score: float
    extractor: str
    sentence: int


DOMAIN_RANGE_MODES = ("strict", "soft")


def domain_range_mode(options: dict[str, Any]) -> str:
    """``strict`` (default): facts outside a property's domain or range are rejected
    (FR-EXT-04). ``soft`` (opt-in, ADR 0022): relations proposed by a model are kept and their
    facts go to review, never ``valid``, with the rule named."""
    mode = str(options.get("domain_range", "strict"))
    if mode not in DOMAIN_RANGE_MODES:
        raise ValidationError(
            f"unknown domain_range mode {mode!r}",
            hint=f"Use one of {list(DOMAIN_RANGE_MODES)}; 'strict' is the default.",
        )
    return mode


@dataclass
class Context:
    """Everything a stage may read or write while processing one document."""

    doc: ParsedDocument
    profile: Profile
    thresholds: dict[str, float]
    entity_namespace: str
    shapes_ttl: str | None = None
    language: str = "en"
    sentences: list[Sentence] = field(default_factory=list[Sentence])
    spacy_docs: dict[int, Any] = field(default_factory=dict[int, Any])  # unit index -> Doc
    mentions: list[Mention] = field(default_factory=list[Mention])
    values: list[ValueMention] = field(default_factory=list[ValueMention])
    relations: list[RelationCandidate] = field(default_factory=list[RelationCandidate])
    facts: list[Fact] = field(default_factory=list[Fact])
    candidates: list[Any] = field(default_factory=list[Any])  # candidates.model.Occurrence
    stats: dict[str, Any] = field(default_factory=dict[str, Any])
    timings: dict[str, float] = field(default_factory=dict[str, float])
    llm_tokens: dict[str, int] = field(default_factory=dict[str, int])
    notes: list[str] = field(default_factory=list[str])

    def threshold(self, name: str, default: float) -> float:
        return float(self.thresholds.get(name, default))

    def class_threshold(self, iri: str | None, default: float = 0.5) -> float:
        """Minimum mention score for a class (FR-ONT-05): the class's own override, else the
        strictest override among its ancestors, else the global ``mention`` threshold."""
        own = class_thresholds(self.profile).get(iri or "")
        return own if own is not None else self.threshold("mention", default)

    def keeps(self, iri: str | None, score: float) -> bool:
        """False only when the class has an override above ``score``; the global threshold
        stays where each stage already applies it."""
        own = class_thresholds(self.profile).get(iri or "")
        return own is None or score >= own

    def unit_language(self, unit_index: int) -> str:
        """The language of a text unit (its own, else the document's; ADR 0028)."""
        units = self.doc.units
        unit = units[unit_index] if 0 <= unit_index < len(units) else None
        if unit is None or unit.index != unit_index:
            unit = next((u for u in units if u.index == unit_index), None)
        return (unit.language if unit is not None else None) or self.language

    def sentence_language(self, index: int) -> str:
        if 0 <= index < len(self.sentences):
            return self.sentences[index].language
        return self.language

    def languages(self) -> list[str]:
        """Languages of the document's units, the document's first."""
        return list(
            dict.fromkeys([self.language, *(self.unit_language(u.index) for u in self.doc.units)])
        )

    def sentence_of(self, offset: int) -> Sentence | None:
        for s in self.sentences:
            if s.start <= offset < s.end:
                return s
        return self.sentences[-1] if self.sentences and offset >= self.sentences[-1].end else None


_CLASS_THRESHOLDS: dict[str, dict[str, float]] = {}


def class_thresholds(profile: Profile) -> dict[str, float]:
    """Effective per-class thresholds of a profile, with inheritance (cached by hash)."""
    key = profile.profile_hash
    if key not in _CLASS_THRESHOLDS:
        own = {c.iri: c.threshold for c in profile.body.concepts if c.threshold is not None}
        out: dict[str, float] = {}
        for c in profile.body.concepts:
            if c.iri in own:
                out[c.iri] = own[c.iri]
            elif inherited := [own[a] for a in c.ancestors if a in own]:
                out[c.iri] = max(inherited)
        _CLASS_THRESHOLDS[key] = out
    return _CLASS_THRESHOLDS[key]


class Stage(Protocol):
    name: ClassVar[str]
    models: ClassVar[tuple[str, ...]]

    def run(self, ctx: Context) -> None: ...


def resolve_device(setting: str) -> str:
    """``cpu`` and ``cuda`` as given; ``auto`` is ``cuda`` when torch sees a GPU, else ``cpu``.
    Torch is imported only for ``auto`` (the server never calls this, TC-12)."""
    if setting not in ("cpu", "cuda", "auto"):
        raise ValidationError(
            f"unknown device {setting!r}",
            hint="Set TEXTLOOM_DEVICE to cpu, cuda or auto.",
        )
    if setting != "auto":
        return setting
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


class ModelLoader:
    """Loads registered models once per process, with pinned revisions (NFR-DEP-02)."""

    def __init__(
        self, policy: LicencePolicy, cache_dir: Path, offline: bool = False, device: str = "cpu"
    ) -> None:
        self.policy = policy
        self.cache_dir = cache_dir
        self.offline = offline
        self.device_setting = device
        self._device: str | None = None
        self._cache: dict[str, Any] = {}

    @property
    def device(self) -> str:
        """The torch device models load on: ``cpu`` unless configured (``cuda``/``auto``)."""
        if self._device is None:
            self._device = resolve_device(self.device_setting)
        return self._device

    def entry(self, key: str) -> ModelEntry:
        return require_model(key, self.policy)

    def snapshot(self, entry: ModelEntry) -> str:
        """Local folder of the pinned revision, with the files ``textloom models download``
        fetches (safetensors weights, configs, tokenizers; never pickled ``.bin`` weights).
        Offline (production) it only resolves the cache; online it fills it first."""
        from huggingface_hub import (  # pyright: ignore[reportMissingTypeStubs]
            snapshot_download,  # pyright: ignore[reportUnknownVariableType]
        )

        path = str(
            snapshot_download(
                entry.hub_id,
                revision=entry.revision,
                cache_dir=str(self.cache_dir),
                allow_patterns=list(HUB_FILES),
            )
        )
        # The backbone GLiNER names in its config is loaded by name at ``main``.
        for dep in entry.requires:
            dep_entry = self.entry(dep)
            pin_main_ref(str(self.cache_dir), dep_entry.hub_id, dep_entry.revision)
        return path

    def get(self, key: str, factory: Callable[[ModelEntry, str], Any]) -> Any:
        if key not in self._cache:
            entry = self.entry(key)
            if self.offline:
                os.environ["HF_HUB_OFFLINE"] = "1"
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            try:
                self._cache[key] = factory(entry, str(self.cache_dir))
            except OSError as exc:
                raise UpstreamUnavailableError(
                    f"cannot load model {entry.hub_id}@{entry.revision[:12]}: {exc}"[:400],
                    hint="Download the models into TEXTLOOM_MODEL_CACHE at build time "
                    "(offline mode forbids runtime downloads), or check network access.",
                ) from exc
        return self._cache[key]

    def memo(self, key: str, factory: Callable[[], Any]) -> Any:
        """Cache a resource that is not a registered model (e.g. ``spacy.blank``)."""
        if key not in self._cache:
            self._cache[key] = factory()
        return self._cache[key]

    def loaded(self) -> list[str]:
        return sorted(self._cache)


def stage_classes() -> dict[str, type[Any]]:
    out: dict[str, type[Any]] = {}
    for ep in entry_points(group="textloom.stages"):
        out[ep.name] = ep.load()
    return out


class Pipeline:
    def __init__(self, stages: list[Any], thresholds: dict[str, float]) -> None:
        self.stages = stages
        self.thresholds = thresholds

    @classmethod
    def build(
        cls,
        stage_names: list[str],
        thresholds: dict[str, float],
        loader: ModelLoader,
        options: dict[str, Any] | None = None,
    ) -> Pipeline:
        available = stage_classes()
        stages: list[Any] = []
        for name in stage_names:
            if name == "parse":
                continue  # parsing happens before the pipeline (documents arrive parsed)
            if name not in available:
                raise NotFoundError(
                    f"pipeline stage {name!r} is not installed",
                    hint="Install the worker extra (textloom-kg[nlp]) or remove the stage.",
                )
            stages.append(available[name](loader=loader, options=options or {}))
        return cls(stages, thresholds)

    def run(
        self,
        doc: ParsedDocument,
        profile: Profile,
        entity_namespace: str,
        shapes_ttl: str | None = None,
    ) -> Context:
        random.seed(0)  # FR-EXT-09: fixed seeds
        try:
            import torch

            torch.manual_seed(0)  # pyright: ignore[reportUnknownMemberType]
        except ImportError:  # pragma: no cover - server-only installs
            pass
        ctx = Context(
            doc=doc,
            profile=profile,
            thresholds=self.thresholds,
            entity_namespace=entity_namespace,
            shapes_ttl=shapes_ttl,
            language=doc.language or "en",
        )
        pack = get_pack(ctx.language)
        ctx.stats["language_mode"] = "fallback" if pack.fallback else "pack"
        ctx.stats["languages"] = dict(doc.languages) or {ctx.language: 1.0}
        fallback = [lang for lang in ctx.languages() if get_pack(lang).fallback]
        ctx.stats["fallback_languages"] = fallback
        for lang in fallback:
            ctx.notes.append(
                f"no language pack for {lang!r}: language-neutral fallback (FR-EXT-11, ADR 0028)"
            )
        for stage in self.stages:
            t0 = time.perf_counter()
            with tracing.span("pipeline.stage", stage=stage.name) as current:  # NFR-OPS-01
                stage.run(ctx)
                tracing.set_attributes(current, mentions=len(ctx.mentions), facts=len(ctx.facts))
            ctx.timings[stage.name] = ctx.timings.get(stage.name, 0.0) + (time.perf_counter() - t0)
        ctx.facts.sort(key=lambda f: (f.status, f.id))
        return ctx
