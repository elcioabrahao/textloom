"""The guide: stage detection, ranked next steps, deliverables (FR-GDE-01..09, ADR 0004).

Everything here is pure: functions of a gathered state, no I/O, deterministic. Gathering
lives in ``server/tools_guide.py``. Each detector is a separate function returning zero or
more :class:`Step`; thresholds come from :class:`GuideThresholds` (defaults below).

M0 signals: G1, G2, G10, G11 plus the setup steps. Later milestones add G3-G9 and G12-G14.

Threshold defaults (FR-GDE-09), configured under ``guide:`` in the config file:

- ``g11_min_issues = 1``: show a weak-guidance step when at least this many items have the
  problem (classes without definition, properties without domain/range).
- ``g11_ambiguous_min = 1``: show the ambiguity step from this many shared labels.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from textloom.config import GuideThresholds

Stage = Literal["setup", "calibrate", "extract", "review", "submit", "maintain"]
Goal = Literal["auto", "setup", "extract", "review", "evaluate"]
Impact = Literal["high", "medium", "low"]
Who = Literal["run", "review", "submit", "operator"]
_IMPACT = {"high": 3.0, "medium": 2.0, "low": 1.0}


class _M(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Step(_M):
    id: str
    signal: str
    title: str
    why: str
    tier: int
    impact: Impact
    effort: int = Field(ge=1, le=3)
    who: Who
    reach: int = 1
    tool: str | None
    args: dict[str, Any] = Field(default_factory=dict[str, Any])
    evidence: dict[str, Any] = Field(default_factory=dict[str, Any])
    actionable: bool = True

    @property
    def score(self) -> float:
        return _IMPACT[self.impact] * math.log2(1 + max(self.reach, 0)) / self.effort


class Deliverable(_M):
    id: str
    title: str
    status: Literal["ready", "partial", "unavailable"]
    why: str
    tool: str | None


class OntologyState(_M):
    source: str
    kind: str
    status: Literal["ok", "failed", "missing"]
    error_code: str | None = None
    error: str | None = None
    profile_hash: str | None = None
    quality: dict[str, Any] | None = None
    model: str | None = None


class CorpusState(_M):
    id: str
    name: str
    documents: dict[str, int] = Field(default_factory=dict[str, int])
    access_errors: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])

    @property
    def usable(self) -> int:
        return self.documents.get("registered", 0) + self.documents.get("parsed", 0)


class WorkspaceState(_M):
    id: str
    name: str
    preset: str
    pipeline_hash: str
    corpus: CorpusState | None
    ontology: OntologyState
    last_preview_profile_hash: str | None = None
    last_preview_pipeline_hash: str | None = None


class SetupState(_M):
    workspaces: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])
    configured_sources: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])
    loaded_sources: list[OntologyState] = Field(default_factory=list[OntologyState])
    corpora: list[CorpusState] = Field(default_factory=list[CorpusState])
    allowed_buckets: list[str] = Field(default_factory=list[str])


class GuideResult(_M):
    stage: Stage
    workspace: str | None
    steps: list[Step]
    deliverables: list[Deliverable]
    unavailable: list[str] = Field(default_factory=list[str])
    workspaces: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])


# --------------------------------------------------------------------------- stage


def needs_preview(ws: WorkspaceState) -> bool:
    """No preview since the last profile or pipeline change (compared by hash)."""
    return (ws.last_preview_profile_hash, ws.last_preview_pipeline_hash) != (
        ws.ontology.profile_hash,
        ws.pipeline_hash,
    )


def detect_stage(ws: WorkspaceState | None) -> Stage:
    """FR-GDE-02. M0 distinguishes setup, calibrate and extract."""
    if ws is None or ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return "setup"
    if needs_preview(ws):
        return "calibrate"
    return "extract"


# --------------------------------------------------------------------------- setup steps


def setup_steps(state: SetupState) -> list[Step]:
    """Steps without a workspace: connect an ontology, register a corpus, create a workspace."""
    steps: list[Step] = []
    ok_sources = [s for s in state.loaded_sources if s.status == "ok"]
    failed_sources = [s for s in state.loaded_sources if s.status == "failed"]
    if not ok_sources:
        if state.configured_sources:
            first = state.configured_sources[0]["name"]
            steps.append(
                Step(
                    id="S1-connect-ontology",
                    signal="setup",
                    title="Connect the ontology that will guide the reading",
                    why=(
                        "Textloom reads documents through your ontology: its terms, synonyms "
                        "and definitions decide what it looks for. Loading it also tells you "
                        "how well it can guide the work."
                    ),
                    tier=1,
                    impact="high",
                    effort=1,
                    who="run",
                    tool="load_ontology",
                    args={"source": first},
                    evidence={
                        "configured_sources": [s["name"] for s in state.configured_sources],
                        "failed": [s.source for s in failed_sources],
                    },
                )
            )
        else:
            steps.append(
                Step(
                    id="S1-configure-ontology-source",
                    signal="setup",
                    title="Ask the operator to configure an ontology source",
                    why="No ontology source (file, Git release or Lakeloom model) is set up yet.",
                    tier=1,
                    impact="high",
                    effort=2,
                    who="operator",
                    tool=None,
                    actionable=False,
                )
            )
    if not state.corpora:
        if state.allowed_buckets:
            steps.append(
                Step(
                    id="S2-register-corpus",
                    signal="setup",
                    title="Point Textloom at the documents to read",
                    why=(
                        "A corpus is the set of documents (PDF, Word, text) in your buckets "
                        "that Textloom will read. Documents stay where they are."
                    ),
                    tier=1,
                    impact="high",
                    effort=1,
                    who="run",
                    tool="register_corpus",
                    args={"name": "documents", "uris": [state.allowed_buckets[0]]},
                    evidence={"allowed_buckets": state.allowed_buckets},
                )
            )
        else:
            steps.append(
                Step(
                    id="S2-configure-bucket",
                    signal="setup",
                    title="Ask the operator to allow a bucket with your documents",
                    why="Textloom only reads buckets the operator has allowed, and none is.",
                    tier=1,
                    impact="high",
                    effort=2,
                    who="operator",
                    tool=None,
                    actionable=False,
                )
            )
    if ok_sources and state.corpora:
        corpus, source = state.corpora[0], ok_sources[0]
        steps.append(
            Step(
                id="S3-create-workspace",
                signal="setup",
                title="Create a workspace that ties the documents to the ontology",
                why=(
                    "A workspace keeps one set of documents, one ontology and the reading "
                    "settings together, so results and next steps stay consistent."
                ),
                tier=1,
                impact="high",
                effort=1,
                who="run",
                tool="create_workspace",
                args={
                    "name": f"{corpus.name}-{source.source}",
                    "corpus": corpus.name,
                    "ontology_source": source.source,
                    "preset": "balanced",
                },
                evidence={"corpus_documents": corpus.documents, "ontology": source.source},
            )
        )
    for ws in state.workspaces:
        steps.append(
            Step(
                id=f"S0-continue-{ws['name']}",
                signal="setup",
                title=f"Continue with workspace '{ws['name']}'",
                why="This workspace already exists; ask the guide where it stands.",
                tier=2,
                impact="medium",
                effort=1,
                who="run",
                tool="get_next_steps",
                args={"workspace": ws["name"]},
            )
        )
    return steps


# --------------------------------------------------------------------------- detectors

Detector = Callable[[WorkspaceState, GuideThresholds], list[Step]]


def detect_g1(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G1 (tier 1): ontology source unreachable or profile compilation failed."""
    if ws.ontology.status == "ok":
        return []
    transient = ws.ontology.error_code in ("upstream_unavailable", "rate_limited")
    return [
        Step(
            id="G1-ontology-unavailable",
            signal="G1",
            title="The ontology could not be loaded",
            why=(
                "Nothing can be read until the ontology loads. "
                + (
                    "The source seems temporarily unreachable; try again."
                    if transient
                    else "The source or the file needs fixing by whoever manages it."
                )
            ),
            tier=1,
            impact="high",
            effort=1 if transient else 2,
            who="run" if transient else "operator",
            tool="load_ontology",
            args={"workspace": ws.name},
            evidence={
                "source": ws.ontology.source,
                "error": ws.ontology.error_code,
                "message": ws.ontology.error,
            },
            actionable=transient or ws.ontology.status == "missing",
        )
    ]


def detect_g2(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G2 (tier 1): corpus URIs outside allowed buckets or credentials failing; also an
    empty corpus."""
    if ws.corpus is None:
        return []
    steps: list[Step] = []
    if ws.corpus.access_errors:
        steps.append(
            Step(
                id="G2-corpus-access",
                signal="G2",
                title="Some document locations cannot be read",
                why=(
                    "Part of the corpus is outside the allowed buckets or its credentials fail. "
                    "Only the operator can change bucket access."
                ),
                tier=1,
                impact="high",
                effort=2,
                who="operator",
                reach=len(ws.corpus.access_errors),
                tool=None,
                evidence={"errors": ws.corpus.access_errors[:5]},
                actionable=False,
            )
        )
    if ws.corpus.usable == 0:
        steps.append(
            Step(
                id="G2-corpus-empty",
                signal="G2",
                title="No readable documents were found in the corpus",
                why="Check the locations, add documents (PDF, Word, text), then refresh.",
                tier=1,
                impact="high",
                effort=1,
                who="run",
                tool="refresh_corpus",
                args={"corpus": ws.corpus.name},
                evidence={"documents": ws.corpus.documents},
            )
        )
    return steps


def detect_g10(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G10 (tier 3): profile or pipeline changed with no preview since."""
    if ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return []
    if not needs_preview(ws):
        return []
    first = ws.last_preview_profile_hash is None
    return [
        Step(
            id="G10-preview",
            signal="G10",
            title="Try the reading on a few documents first",
            why=(
                "A quick preview shows what Textloom finds before a full run, so you can "
                "adjust settings or add local synonyms cheaply."
                if first
                else "The ontology or the settings changed since the last preview; check "
                "the effect on a few documents before running everything."
            ),
            tier=3,
            impact="high",
            effort=1,
            who="run",
            reach=min(ws.corpus.usable, 3),
            tool="preview_extraction",
            args={"workspace": ws.name, "limit": 3},
            evidence={"documents": ws.corpus.usable, "first_preview": first},
        )
    ]


def _issue(quality: dict[str, Any], key: str) -> dict[str, Any]:
    value: object = quality.get(key)
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _count(quality: dict[str, Any], key: str) -> int:
    return int(_issue(quality, key).get("count", 0))


def _sample(quality: dict[str, Any], key: str) -> Any:
    return _issue(quality, key).get("sample", [])


def detect_g11(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G11 (tier 4): weak guidance from the ontology (FR-ONT-04)."""
    q = ws.ontology.quality
    if ws.ontology.status != "ok" or not q:
        return []
    in_lakeloom = ws.ontology.kind == "lakeloom"
    fix_tool = "lakeloom:get_next_steps" if in_lakeloom else None
    fix_args: dict[str, Any] = {"model": ws.ontology.model} if in_lakeloom else {}
    where = (
        "in Lakeloom (its own guide lists the fixes)" if in_lakeloom else "at the ontology source"
    )
    steps: list[Step] = []
    missing = _count(q, "classes_without_label") + _count(q, "classes_without_definition")
    if missing >= t.g11_min_issues:
        steps.append(
            Step(
                id="G11-definitions",
                signal="G11",
                title="Some terms have no label or definition",
                why=(
                    "Labels and definitions are how Textloom recognises a term in text. "
                    f"Adding them {where} improves what is found."
                ),
                tier=4,
                impact="medium",
                effort=2,
                who="review",
                reach=missing,
                tool=fix_tool,
                args=fix_args,
                evidence={
                    "without_label": _sample(q, "classes_without_label"),
                    "without_definition": _sample(q, "classes_without_definition"),
                },
                actionable=in_lakeloom,
            )
        )
    rel_gaps = _count(q, "object_properties_without_domain_range")
    if rel_gaps >= t.g11_min_issues:
        steps.append(
            Step(
                id="G11-domain-range",
                signal="G11",
                title="Some relationships do not say which kinds of things they connect",
                why=(
                    "Without this, Textloom cannot check whether a relationship found in "
                    f"text makes sense. Adding it {where} makes results safer."
                ),
                tier=4,
                impact="medium",
                effort=2,
                who="review",
                reach=rel_gaps,
                tool=fix_tool,
                args=fix_args,
                evidence={"relations": _sample(q, "object_properties_without_domain_range")},
                actionable=in_lakeloom,
            )
        )
    n_amb = _count(q, "ambiguous_labels")
    if n_amb >= t.g11_ambiguous_min:
        raw_sample: object = _sample(q, "ambiguous_labels")
        sample = cast(dict[str, Any], raw_sample) if isinstance(raw_sample, dict) else {}
        steps.append(
            Step(
                id="G11-ambiguous",
                signal="G11",
                title="Some words point to more than one term",
                why=(
                    "When two terms share a label, every match of that word needs a human "
                    "decision. Make the labels distinct at the source, or tell this workspace "
                    "to ignore the word."
                ),
                tier=4,
                impact="low",
                effort=1,
                who="run",
                reach=n_amb,
                tool="update_workspace",
                args={"workspace": ws.name, "overrides": {"stop_terms": sorted(sample)[:5]}},
                evidence={"shared_labels": sample},
            )
        )
    n_short = _count(q, "unmatchable_labels")
    if n_short >= t.g11_min_issues:
        steps.append(
            Step(
                id="G11-short-labels",
                signal="G11",
                title="Some synonyms are too short to find in text",
                why=(
                    "A one-letter synonym would match ordinary words, so Textloom ignores it. "
                    "Add a longer synonym for this workspace, or at the source."
                ),
                tier=4,
                impact="low",
                effort=1,
                who="run",
                reach=n_short,
                tool="update_workspace",
                args={"workspace": ws.name, "overrides": {"local_synonyms": {}}},
                evidence={"labels": _sample(q, "unmatchable_labels")},
            )
        )
    return steps


DETECTORS: tuple[Detector, ...] = (detect_g1, detect_g2, detect_g10, detect_g11)


# --------------------------------------------------------------------------- ranking


def rank(steps: Sequence[Step]) -> list[Step]:
    """FR-GDE-04: tier, then actionable first, then impact * log2(1 + reach) / effort, then id."""
    return sorted(steps, key=lambda s: (s.tier, not s.actionable, -round(s.score, 9), s.id))


_GOAL_TIERS: dict[str, set[int]] = {
    "auto": {1, 2, 3, 4},
    "setup": {1, 2},
    "extract": {1, 3, 4},
    "review": {1, 2},
    "evaluate": {4},
}


def filter_goal(steps: Sequence[Step], goal: Goal) -> list[Step]:
    """FR-GDE-06."""
    tiers = _GOAL_TIERS[goal]
    out = [s for s in steps if s.tier in tiers]
    if goal == "setup":
        out = [s for s in out if s.signal in ("setup", "G1", "G2")]
    if goal == "evaluate":
        out = [s for s in out if s.signal == "G14" or s.tier == 4]
    return out


# --------------------------------------------------------------------------- deliverables


def deliverables(ws: WorkspaceState | None) -> list[Deliverable]:
    """FR-GDE-07: what can already be handed to people."""
    profile_ready = ws is not None and ws.ontology.status == "ok"
    previewed = ws is not None and ws.last_preview_profile_hash is not None
    return [
        Deliverable(
            id="ontology-quality-report",
            title="How well the ontology can guide extraction",
            status="ready" if profile_ready else "unavailable",
            why="Compiled with the ontology." if profile_ready else "Load an ontology first.",
            tool="get_workspace" if profile_ready else "load_ontology",
        ),
        Deliverable(
            id="coverage-report",
            title="Which terms appear in the documents",
            status="partial" if previewed else "unavailable",
            why="A preview covers a few documents; a full run arrives with extraction jobs."
            if previewed
            else "Run a preview or an extraction first.",
            tool="preview_extraction",
        ),
        Deliverable(
            id="facts-graph",
            title="Facts with evidence (Turtle / JSON-LD)",
            status="unavailable",
            why="No extraction job has run yet.",
            tool="start_extraction_job",
        ),
        Deliverable(
            id="candidate-list",
            title="New terms and synonyms for Lakeloom (CSV)",
            status="unavailable",
            why="Candidates come from an extraction job.",
            tool="list_candidates",
        ),
        Deliverable(
            id="review-summary",
            title="What the specialist accepted or rejected",
            status="unavailable",
            why="Nothing has been reviewed yet.",
            tool="list_candidates",
        ),
        Deliverable(
            id="benchmark-report",
            title="Measured quality on open benchmarks",
            status="unavailable",
            why="No benchmark has run for this configuration.",
            tool="run_benchmark",
        ),
    ]


# --------------------------------------------------------------------------- entry point


def next_steps(
    ws: WorkspaceState | None,
    setup: SetupState,
    *,
    goal: Goal = "auto",
    limit: int = 5,
    thresholds: GuideThresholds | None = None,
    unavailable: Sequence[str] = (),
) -> GuideResult:
    """FR-GDE-01: stage, up to ``limit`` ranked steps and deliverables. Pure."""
    thresholds = thresholds or GuideThresholds()
    if ws is None:
        steps = setup_steps(setup)
    else:
        steps = [step for detector in DETECTORS for step in detector(ws, thresholds)]
    ranked = rank(filter_goal(steps, goal))[: max(0, limit)]
    return GuideResult(
        stage=detect_stage(ws),
        workspace=ws.name if ws else None,
        steps=ranked,
        deliverables=deliverables(ws),
        unavailable=sorted(set(unavailable)),
        workspaces=setup.workspaces if ws is None else [],
    )


def next_hint(result: GuideResult) -> str:
    """FR-GDE-10: the one-line ``next`` hint appended to state-changing tool results."""
    actionable = [s for s in result.steps if s.actionable]
    if not actionable:
        if result.steps:
            s = result.steps[0]
            return f"next: {s.title} (for the {s.who}; nothing for you to call now)"
        return "next: nothing pending; call get_next_steps for the full picture"
    s = actionable[0]
    return f"next: {s.title} → ask the user, then call {s.tool} with {s.args}"
