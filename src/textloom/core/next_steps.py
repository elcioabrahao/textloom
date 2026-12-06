"""The guide: stage detection, ranked next steps, deliverables (FR-GDE-01..09, ADR 0004).

Everything here is pure: functions of a gathered state, no I/O, deterministic. Gathering
lives in ``server/tools_guide.py``. Each detector is a separate function returning zero or
more :class:`Step`; thresholds come from :class:`GuideThresholds` (defaults below).

M0 signals: G1, G2, G10, G11 plus the setup steps. Later milestones add G3-G9 and G12-G16
(G15 languages, ADR 0028; G16 where results go, ADR 0029).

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


class JobState(_M):
    id: str
    status: str
    profile_hash: str
    pipeline_hash: str
    documents: int = 0
    failed: int = 0
    facts: dict[str, int] = Field(default_factory=dict[str, int])
    documents_without_facts: int = 0
    facts_by_predicate: dict[str, int] = Field(default_factory=dict[str, int])
    rejected_by_predicate: dict[str, int] = Field(default_factory=dict[str, int])
    rejected_by_rule: dict[str, int] = Field(default_factory=dict[str, int])
    classes_with_facts: int = 0


class BenchmarkState(_M):
    runs_for_config: int = 0
    regression: dict[str, Any] | None = None


class ReviewState(_M):
    candidates: int = 0
    unmarked: int = 0
    accepted_unsubmitted: int = 0
    marks: dict[str, int] = Field(default_factory=dict[str, int])
    #: Facts flagged needs_review that nobody has decided on (mark_facts; ADR 0029).
    facts_pending: int | None = None


class SubmissionState(_M):
    proposal_id: str
    status: str
    candidates: int = 0
    model: str = ""
    #: Applied in Lakeloom after the workspace's ontology was last loaded (G6, ADR 0030).
    applied_after_load: bool = False


class LanguageState(_M):
    """What the guide knows about the corpus languages (G15, ADR 0028)."""

    #: The user's answers, as workspace options; ``None`` = not asked yet.
    multilingual: bool | None = None
    detect_languages_first: bool | None = None
    #: Parsed documents by detected main language.
    documents_by_language: dict[str, int] = Field(default_factory=dict[str, int])
    #: Usable documents whose language is not known yet (never parsed).
    undetected_documents: int = 0
    mixed_documents: int = 0
    survey_job: str | None = None  # a running survey
    #: Languages present without a language pack (read in fallback mode).
    fallback_languages: list[str] = Field(default_factory=list[str])
    #: Share of concepts with a label in each corpus language.
    label_coverage: dict[str, float] = Field(default_factory=dict[str, float])


class WorkspaceState(_M):
    id: str
    name: str
    preset: str
    pipeline_hash: str
    corpus: CorpusState | None
    ontology: OntologyState
    last_preview_profile_hash: str | None = None
    last_preview_pipeline_hash: str | None = None
    active_job: JobState | None = None
    last_job: JobState | None = None
    changed_documents: int = 0
    hours_since_refresh: float | None = None
    benchmark: BenchmarkState | None = None
    review: ReviewState | None = None
    submissions: list[SubmissionState] = Field(default_factory=list[SubmissionState])
    lakeloom_model: str | None = None
    release: str | None = None
    latest_release: str | None = None
    languages: LanguageState = Field(default_factory=LanguageState)
    #: The user's answer to the delivery question (G16): "lakeloom", "local" or None.
    deliver_to: str | None = None
    #: A Lakeloom endpoint is configured on this server.
    lakeloom_available: bool = False
    #: Jobs whose facts were exported (any format), most recent first.
    exported_jobs: list[str] = Field(default_factory=list[str])

    @property
    def current_job(self) -> JobState | None:
        """The last finished job, if it ran with the current profile and pipeline."""
        j = self.last_job
        if j and (j.profile_hash, j.pipeline_hash) == (
            self.ontology.profile_hash,
            self.pipeline_hash,
        ):
            return j
        return None


class SetupState(_M):
    workspaces: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])
    configured_sources: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])
    loaded_sources: list[OntologyState] = Field(default_factory=list[OntologyState])
    corpora: list[CorpusState] = Field(default_factory=list[CorpusState])
    allowed_buckets: list[str] = Field(default_factory=list[str])
    default_preset: str = "balanced"


class GuideResult(_M):
    stage: Stage
    workspace: str | None
    steps: list[Step]
    deliverables: list[Deliverable]
    unavailable: list[str] = Field(default_factory=list[str])
    workspaces: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]])


# --------------------------------------------------------------------------- stage


def pending_facts(ws: WorkspaceState) -> int:
    """Facts flagged needs_review without a person's decision."""
    j = ws.current_job
    if j is None:
        return 0
    if ws.review is not None and ws.review.facts_pending is not None:
        return ws.review.facts_pending
    return j.facts.get("needs_review", 0)


def needs_preview(ws: WorkspaceState) -> bool:
    """No preview since the last profile or pipeline change (compared by hash)."""
    return (ws.last_preview_profile_hash, ws.last_preview_pipeline_hash) != (
        ws.ontology.profile_hash,
        ws.pipeline_hash,
    )


def detect_stage(ws: WorkspaceState | None) -> Stage:
    """FR-GDE-02. ``submit`` arrives with candidates in M2."""
    if ws is None or ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return "setup"
    if ws.active_job is not None:
        return "extract"
    if ws.current_job is None and needs_preview(ws):
        return "calibrate"
    job = ws.current_job
    if job is None or job.status == "failed":
        return "extract"
    rv = ws.review
    if pending_facts(ws) > 0 or (rv is not None and rv.unmarked > 0):
        return "review"
    waiting = any(s.status in ("draft", "submitted", "changes_requested") for s in ws.submissions)
    if (rv is not None and rv.accepted_unsubmitted > 0) or waiting:
        return "submit"
    return "maintain"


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
    # The newest corpus without a workspace (corpora are listed oldest first), so the step
    # after register_corpus is about the corpus just registered.
    used = {w.get("corpus_id") for w in state.workspaces}
    free = [c for c in state.corpora if c.id not in used]
    if ok_sources and free:
        corpus, source = free[-1], ok_sources[0]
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
                    "preset": state.default_preset,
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


def detect_run(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """Flow (tier 2): calibrated, nothing running, no finished job for this configuration."""
    if ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return []
    if ws.active_job is not None or ws.current_job is not None:
        return []
    if needs_preview(ws) and ws.last_job is None:
        return []  # preview first (G10)
    lg = ws.languages
    if (
        ws.last_job is None
        and lg.detect_languages_first
        and (lg.undetected_documents > 0 or lg.survey_job)
    ):
        return []  # the user asked to know the languages first (G15)
    return [
        Step(
            id="X1-run-extraction",
            signal="flow",
            title="Read all the documents",
            why=(
                "The preview looked at a few documents; a full run extracts facts with evidence "
                "from all of them. You will see an estimate before anything runs."
            ),
            tier=2,
            impact="high",
            effort=1,
            who="run",
            reach=ws.corpus.usable,
            tool="start_extraction_job",
            args={"workspace": ws.name},
            evidence={"documents": ws.corpus.usable},
        )
    ]


def detect_g3(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G3 (tier 1): the last job failed, or more than ``g3_failed_document_share`` (default
    10%) of its documents failed."""
    j = ws.last_job
    if j is None or j.documents == 0:
        return []
    share = j.failed / j.documents
    if j.status != "failed" and share <= t.g3_failed_document_share:
        return []
    return [
        Step(
            id="G3-inspect-failures",
            signal="G3",
            title="Some documents could not be read",
            why="See which documents failed and why (scanned PDFs, damaged files, limits).",
            tier=1,
            impact="high",
            effort=1,
            who="run",
            reach=j.failed,
            tool="get_job",
            args={"job": j.id},
            evidence={"failed": j.failed, "documents": j.documents},
        ),
        Step(
            id="G3-retry-failed",
            signal="G3",
            title="Retry the documents that failed",
            why="After fixing the cause, run only the failed documents again.",
            tier=1,
            impact="medium",
            effort=1,
            who="run",
            reach=j.failed,
            tool="start_extraction_job",
            args={"workspace": ws.name, "only_failed": True},
            evidence={"failed": j.failed},
        ),
    ]


def detect_g4(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G4 (tier 2): a job is queued or running."""
    j = ws.active_job
    if j is None:
        return []
    return [
        Step(
            id="G4-job-running",
            signal="G4",
            title="The extraction is running",
            why="Workers are reading the documents; check progress or wait.",
            tier=2,
            impact="medium",
            effort=1,
            who="run",
            reach=j.documents,
            tool="get_job",
            args={"job": j.id},
            evidence={"status": j.status},
        )
    ]


def detect_g7_facts(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G7, facts part (tier 2): facts flagged ``needs_review`` without a decision."""
    n = pending_facts(ws)
    if n == 0:
        return []
    return [
        Step(
            id="G7-review-facts",
            signal="G7",
            title="Some facts need a human decision",
            why=(
                "The extractors disagreed or were not confident enough. A specialist "
                "looks at the evidence (get_evidence) and decides with mark_facts: accepted "
                "facts become valid and are exported, rejected ones are left out."
            ),
            tier=2,
            impact="high",
            effort=2,
            who="review",
            reach=n,
            tool="list_facts",
            args={"workspace": ws.name, "status": "needs_review"},
            evidence={"needs_review": n},
        )
    ]


def detect_g7_candidates(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G7, candidates part (tier 2): candidates nobody has decided on yet."""
    rv = ws.review
    if ws.current_job is None or rv is None or rv.unmarked == 0:
        return []
    return [
        Step(
            id="G7-review-candidates",
            signal="G7",
            title="Review the new terms and synonyms found in the documents",
            why=(
                "Each suggestion comes with the passages it was found in. A specialist "
                "accepts, rejects (with a reason) or defers it; accepted ones go to "
                "Lakeloom as proposals or into an ontology patch, as the user chose."
            ),
            tier=2,
            impact="high",
            effort=2,
            who="review",
            reach=rv.unmarked,
            tool="list_candidates",
            args={"workspace": ws.name, "mark": "unmarked"},
            evidence={"unmarked": rv.unmarked, "candidates": rv.candidates},
        )
    ]


def detect_g5(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G5 (tier 2): accepted candidates not yet delivered, where the user chose (G16):
    Lakeloom drafts, or locally an ontology patch plus the workspace's local synonyms.
    Nothing is proposed before the user has answered the delivery question."""
    rv = ws.review
    if rv is None or rv.accepted_unsubmitted == 0 or ws.deliver_to is None:
        return []
    n = rv.accepted_unsubmitted
    evidence: dict[str, Any] = {"accepted_unsubmitted": n}
    if ws.deliver_to == "local":
        return [
            Step(
                id="G5-deliver-locally",
                signal="G5",
                title="Deliver the accepted suggestions as an ontology patch",
                why=(
                    "Textloom writes them as a SKOS/Turtle patch, with the source passage of "
                    "each change, for whoever maintains the ontology to merge; accepted "
                    "synonyms are also added to this workspace so the next run uses them."
                ),
                tier=2,
                impact="high",
                effort=1,
                who="submit",
                reach=n,
                tool="deliver_candidates_locally",
                args={"workspace": ws.name},
                evidence=evidence,
            )
        ]
    if not ws.lakeloom_available:
        return [
            Step(
                id="G5-lakeloom-missing",
                signal="G5",
                title="Lakeloom is not configured: deliver locally, or ask the operator",
                why=(
                    "The user chose Lakeloom, but this server has no Lakeloom endpoint. Ask "
                    "the user whether to deliver locally instead (an ontology patch and the "
                    "workspace's local synonyms), or ask the operator to configure Lakeloom."
                ),
                tier=2,
                impact="high",
                effort=1,
                who="run",
                reach=n,
                tool="update_workspace",
                args={"workspace": ws.name, "options": {"deliver_to": "local"}},
                evidence=evidence,
            )
        ]
    args: dict[str, Any] = {"workspace": ws.name}
    if ws.lakeloom_model:
        args["model"] = ws.lakeloom_model
    return [
        Step(
            id="G5-send-to-lakeloom",
            signal="G5",
            title="Send the accepted suggestions to Lakeloom as drafts",
            why=(
                "They become draft proposals with the source passages attached. "
                "Nothing changes in the model until a reviewer approves in Lakeloom."
            ),
            tier=2,
            impact="high",
            effort=1,
            who="submit",
            reach=n,
            tool="submit_to_lakeloom",
            args=args,
            evidence=evidence,
        )
    ]


def detect_g6(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G6: Lakeloom proposals from this workspace waiting for someone (tier 2), or applied
    since the ontology was last loaded (tier 3: reload it so the new terms are recognised;
    G8 compares releases, and applying a proposal publishes none)."""
    steps: list[Step] = []
    drafts = [s for s in ws.submissions if s.status == "draft"]
    waiting = [s for s in ws.submissions if s.status == "submitted"]
    changes = [s for s in ws.submissions if s.status == "changes_requested"]
    if drafts:
        steps.append(
            Step(
                id="G6-submit-drafts",
                signal="G6",
                title="Submit the Lakeloom drafts for review",
                why="The drafts exist in Lakeloom but no reviewer sees them until they are "
                "submitted. Use Lakeloom's submit_proposal (or submit_to_lakeloom with submit).",
                tier=2,
                impact="high",
                effort=1,
                who="submit",
                reach=len(drafts),
                tool="lakeloom:submit_proposal",
                args={"proposal_id": drafts[0].proposal_id},
                evidence={"drafts": [s.proposal_id for s in drafts]},
            )
        )
    if changes:
        steps.append(
            Step(
                id="G6-changes-requested",
                signal="G6",
                title="A Lakeloom reviewer asked for changes",
                why="Read the reviewer's note in Lakeloom and revise the proposal there.",
                tier=2,
                impact="high",
                effort=2,
                who="submit",
                reach=len(changes),
                tool="lakeloom:get_proposal",
                args={"proposal_id": changes[0].proposal_id},
                evidence={"proposals": [s.proposal_id for s in changes]},
            )
        )
    applied = [s for s in ws.submissions if s.status == "applied" and s.applied_after_load]
    if applied:
        from_lakeloom = ws.ontology.kind == "lakeloom"
        steps.append(
            Step(
                id="G6-reload-after-applied",
                signal="G6",
                title="Your proposals were approved in Lakeloom: reload the ontology",
                why=(
                    "A reviewer applied proposals from this workspace. Reload the ontology so "
                    "the new terms and synonyms are recognised in the next run (then preview "
                    "again); the candidates they came from will not be suggested again."
                    if from_lakeloom
                    else "A reviewer applied proposals from this workspace in Lakeloom, but "
                    "this workspace reads its ontology from a file or Git release. Ask the "
                    "operator to publish the updated model there; the guide then suggests "
                    "reloading it."
                ),
                tier=3,
                impact="high",
                effort=1,
                who="run" if from_lakeloom else "operator",
                reach=sum(s.candidates for s in applied) or len(applied),
                tool="load_ontology" if from_lakeloom else None,
                args={"workspace": ws.name} if from_lakeloom else {},
                evidence={"proposals": [s.proposal_id for s in applied]},
                actionable=from_lakeloom,
            )
        )
    if waiting:
        steps.append(
            Step(
                id="G6-waiting-review",
                signal="G6",
                title="Proposals are waiting for a Lakeloom reviewer",
                why="A person with review rights in Lakeloom decides; check back later.",
                tier=2,
                impact="medium",
                effort=1,
                who="review",
                reach=len(waiting),
                tool="get_submissions",
                args={"workspace": ws.name, "refresh": True},
                evidence={"proposals": [s.proposal_id for s in waiting]},
                actionable=False,
            )
        )
    return steps


def detect_g8(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G8 (tier 3): a newer ontology release exists at the source."""
    if not ws.latest_release or ws.latest_release == ws.release:
        return []
    from textloom.ontology.loaders import semver_key

    if ws.release and semver_key(ws.latest_release) <= semver_key(ws.release):
        return []
    in_lakeloom = ws.ontology.kind == "lakeloom"
    return [
        Step(
            id="G8-new-release",
            signal="G8",
            title="A newer version of the ontology is available",
            why=(
                "Results were produced with an older release. Reload it, preview, and re-run; "
                "unchanged documents are reused."
            ),
            tier=3,
            impact="high",
            effort=1 if in_lakeloom else 2,
            who="run" if in_lakeloom else "operator",
            tool="load_ontology",
            args={"workspace": ws.name},
            evidence={"current": ws.release, "latest": ws.latest_release},
            actionable=in_lakeloom,
        )
    ]


def detect_g9(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G9 (tier 3): documents changed since the last job; or the corpus was not refreshed for
    ``g9_refresh_hours`` (default 24)."""
    steps: list[Step] = []
    if ws.corpus is None or ws.last_job is None:
        return steps
    if ws.hours_since_refresh is not None and ws.hours_since_refresh > t.g9_refresh_hours:
        steps.append(
            Step(
                id="G9-refresh",
                signal="G9",
                title="Check the buckets for new or changed documents",
                why="The document list was last refreshed a while ago.",
                tier=3,
                impact="medium",
                effort=1,
                who="run",
                tool="refresh_corpus",
                args={"corpus": ws.corpus.name},
                evidence={"hours_since_refresh": round(ws.hours_since_refresh, 1)},
            )
        )
    if ws.changed_documents > 0 and ws.active_job is None:
        steps.append(
            Step(
                id="G9-process-delta",
                signal="G9",
                title="Read the documents that are new or changed",
                why="Only the new and changed documents are processed; the rest are reused.",
                tier=3,
                impact="high",
                effort=1,
                who="run",
                reach=ws.changed_documents,
                tool="start_extraction_job",
                args={"workspace": ws.name},
                evidence={"changed_documents": ws.changed_documents},
            )
        )
    return steps


def detect_g12(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G12 (tier 4): many documents without facts (share above
    ``g12_documents_without_facts_share``, default 50%)."""
    j = ws.current_job
    if j is None or j.documents == 0:
        return []
    share = j.documents_without_facts / j.documents
    if share <= t.g12_documents_without_facts_share:
        return []
    return [
        Step(
            id="G12-low-coverage",
            signal="G12",
            title="Many documents produced no facts",
            why=(
                "The ontology's terms may not appear as written, or thresholds are too "
                "strict. Try the 'recall' setting or add local synonyms."
            ),
            tier=4,
            impact="medium",
            effort=1,
            who="run",
            reach=j.documents_without_facts,
            tool="update_workspace",
            args={"workspace": ws.name, "preset": "recall"},
            evidence={
                "documents_without_facts": j.documents_without_facts,
                "documents": j.documents,
            },
        )
    ]


def detect_g13(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G13 (tier 4): a property whose facts are mostly rejected (share above
    ``g13_rejection_share``, default 30%, and at least ``g13_min_rejected``, default 3)."""
    j = ws.current_job
    if j is None:
        return []
    steps: list[Step] = []
    for prop, rejected in sorted(j.rejected_by_predicate.items()):
        total = j.facts_by_predicate.get(prop, 0)
        if rejected >= t.g13_min_rejected and total and rejected / total > t.g13_rejection_share:
            rules = {k: v for k, v in j.rejected_by_rule.items() if k.endswith(prop)}
            local = prop.rsplit("/", 1)[-1].rsplit("#", 1)[-1]  # ontology IRI, not doc text
            steps.append(
                Step(
                    id=f"G13-rejections-{prop.rsplit('/', 1)[-1]}",
                    signal="G13",
                    title=(
                        f"{rejected} of {total} statements about `{local}` break the "
                        "ontology's rules"
                    ),
                    why=(
                        "The text says things the ontology does not allow (for example a value "
                        "on a term outside the property's domain). It may be an extraction "
                        "error, or a gap in the ontology worth raising with its owners."
                    ),
                    tier=4,
                    impact="medium",
                    effort=2,
                    who="review",
                    reach=rejected,
                    tool="list_facts",
                    args={"workspace": ws.name, "status": "rejected", "property": prop},
                    evidence={
                        "property": prop,
                        "rejected": rejected,
                        "total": total,
                        "rules": rules,
                    },
                )
            )
    return steps


def detect_g14(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G14 (tier 4): no benchmark for the current preset configuration, or an F1 drop above
    ``g14_regression_f1`` (default 0.02) between the last two runs."""
    b = ws.benchmark
    if b is None:
        return []
    if b.regression and b.regression.get("drop", 0) > t.g14_regression_f1:
        return [
            Step(
                id="G14-regression",
                signal="G14",
                title="Measured quality dropped since the previous benchmark",
                why="Compare the two runs to see where it got worse before relying on new results.",
                tier=4,
                impact="high",
                effort=1,
                who="run",
                tool="compare_runs",
                args=dict(b.regression.get("args", {})),
                evidence=b.regression,
            )
        ]
    if b.runs_for_config == 0:
        return [
            Step(
                id="G14-no-benchmark",
                signal="G14",
                title="Measure quality on an open benchmark",
                why="A benchmark run shows how precise these settings are on known "
                "answers, so results can be trusted with numbers, not claims.",
                tier=4,
                impact="low",
                effort=2,
                who="operator",
                tool="run_benchmark",
                args={"benchmark": "text2kgbench", "subset": "ci", "system": "hybrid"},
                evidence={},
            )
        ]
    return []


def _language_names(codes: Sequence[str]) -> str:
    return ", ".join(codes)


def detect_g15(ws: WorkspaceState, t: GuideThresholds) -> list[Step]:
    """G15 (ADR 0028): languages of the corpus.

    - ask (tier 3): the user has not said whether the documents may be in several languages;
    - survey (tier 3) / survey running (tier 2): the user wants the languages detected before
      extracting and some documents were never read;
    - labels (tier 4): a corpus language with at least ``g15_min_language_share`` (default 5 %)
      of the documents, where fewer than ``g15_min_label_coverage`` (default 50 %) of the
      ontology's concepts have a label in that language;
    - fallback (tier 4, operator): languages present without a language pack.
    """
    if ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return []
    lg = ws.languages
    steps: list[Step] = []
    seen = dict(lg.documents_by_language)
    if lg.multilingual is None:
        steps.append(
            Step(
                id="G15-ask-languages",
                signal="G15",
                title="Ask which languages the documents are in",
                why=(
                    "Textloom reads every paragraph in its own language and uses the "
                    "ontology's labels in that language. Ask the user: are the documents in "
                    "more than one language, or not in English? If so, should Textloom detect "
                    "the languages before extracting (a quick read, nothing extracted)? Record "
                    "the answers with update_workspace."
                ),
                tier=3,
                impact="high",
                effort=1,
                who="run",
                reach=ws.corpus.usable,
                tool="update_workspace",
                args={
                    "workspace": ws.name,
                    "options": {"multilingual": True, "detect_languages_first": True},
                },
                evidence={"languages_seen": seen},
            )
        )
    if lg.survey_job:
        steps.append(
            Step(
                id="G15-survey-running",
                signal="G15",
                title="The language survey is running",
                why="Workers are reading the documents to detect their languages.",
                tier=2,
                impact="medium",
                effort=1,
                who="run",
                reach=lg.undetected_documents,
                tool="get_job",
                args={"job": lg.survey_job},
            )
        )
    elif lg.detect_languages_first and lg.undetected_documents > 0:
        steps.append(
            Step(
                id="G15-survey",
                signal="G15",
                title="Detect the languages of the documents",
                why=(
                    "You asked to know the languages before extracting. The survey reads each "
                    "document and reports its languages, including documents that mix them; "
                    "nothing is extracted."
                ),
                tier=3,
                impact="high",
                effort=1,
                who="run",
                reach=lg.undetected_documents,
                tool="survey_languages",
                args={"workspace": ws.name},
                evidence={"undetected": lg.undetected_documents, "languages_seen": seen},
            )
        )
    total = sum(seen.values())
    if total:
        frequent = [
            lang
            for lang, n in seen.items()
            if lang != "unknown" and n / total >= t.g15_min_language_share
        ]
        weak = sorted(
            lang for lang in frequent if lg.label_coverage.get(lang, 0.0) < t.g15_min_label_coverage
        )
        if weak:
            in_lakeloom = ws.ontology.kind == "lakeloom"
            steps.append(
                Step(
                    id="G15-labels",
                    signal="G15",
                    title=f"The ontology has few labels in {_language_names(weak)}",
                    why=(
                        "Terms and relationship words are matched with the labels in the "
                        "text's language. Without them only the multilingual models find "
                        "terms, and fewer facts are found. Adding labels in these languages "
                        + (
                            "in Lakeloom (as proposals) helps the most."
                            if in_lakeloom
                            else "at the ontology source helps the most."
                        )
                    ),
                    tier=4,
                    impact="medium",
                    effort=2,
                    who="review",
                    reach=sum(seen[lang] for lang in weak),
                    tool="lakeloom:get_next_steps" if in_lakeloom else None,
                    args={"model": ws.ontology.model} if in_lakeloom else {},
                    evidence={
                        "documents": {lang: seen[lang] for lang in weak},
                        "label_coverage": {lang: lg.label_coverage.get(lang, 0.0) for lang in weak},
                    },
                    actionable=in_lakeloom,
                )
            )
    if lg.fallback_languages:
        steps.append(
            Step(
                id="G15-fallback",
                signal="G15",
                title=(
                    f"Documents in {_language_names(lg.fallback_languages)} are read without "
                    "a language pack"
                ),
                why=(
                    "They are read with language-neutral tools (sentences, labels, dates), "
                    "without lemmas or pattern-based term suggestions. The operator can install "
                    "a language pack for better results."
                ),
                tier=4,
                impact="low",
                effort=2,
                who="operator",
                reach=sum(seen.get(lang, 0) for lang in lg.fallback_languages) or 1,
                tool=None,
                evidence={"languages": lg.fallback_languages},
                actionable=False,
            )
        )
    return steps


def detect_g16(ws: WorkspaceState, _t: GuideThresholds) -> list[Step]:
    """G16 (ADR 0029): where the results go.

    - ask: the user has not said whether the reviewed vocabulary goes to Lakeloom or stays
      local (an ontology patch, local synonyms) with results exported in standard formats.
      Tier 3 during setup, tier 2 once a job has results;
    - export facts (tier 2): the current job has valid facts that were never exported.
      Facts never go to Lakeloom (it governs the model, not the facts), so this step shows
      for both answers.
    """
    if ws.ontology.status != "ok" or ws.corpus is None or ws.corpus.usable == 0:
        return []
    steps: list[Step] = []
    job = ws.current_job
    has_results = job is not None and job.status in ("succeeded", "partial")
    if ws.deliver_to is None:
        suggestion = "lakeloom" if ws.lakeloom_available else "local"
        lakeloom_note = (
            "Lakeloom is configured on this server."
            if ws.lakeloom_available
            else "Lakeloom is not configured on this server, so local is the only choice "
            "that works now."
        )
        steps.append(
            Step(
                id="G16-ask-delivery",
                signal="G16",
                title="Ask where the results should go: Lakeloom or local files",
                why=(
                    "Ask the user: should new terms and synonyms accepted in review be sent "
                    "to Lakeloom as draft proposals (a reviewer approves them there), or be "
                    "delivered locally without Lakeloom, as an ontology patch (SKOS/Turtle) "
                    "and synonyms applied to this workspace? Either way, facts are exported "
                    "in standard formats (Turtle, JSON-LD, CSV) and the job report in "
                    f"Markdown. {lakeloom_note} Record the answer with update_workspace "
                    "(options.deliver_to)."
                ),
                tier=2 if has_results else 3,
                impact="high",
                effort=1,
                who="run",
                reach=max(1, job.facts.get("valid", 0)) if job else 1,
                tool="update_workspace",
                args={"workspace": ws.name, "options": {"deliver_to": suggestion}},
                evidence={"lakeloom_available": ws.lakeloom_available},
            )
        )
        return steps
    valid = job.facts.get("valid", 0) if job else 0
    if job is not None and has_results and valid > 0 and job.id not in ws.exported_jobs:
        pending = pending_facts(ws)
        steps.append(
            Step(
                id="G16-export-facts",
                signal="G16",
                title="Export the facts in standard formats",
                why=(
                    "Write the facts with their evidence where people and tools can use them: "
                    "CSV for spreadsheets (one row per fact, with the source passage), Turtle "
                    "or JSON-LD for a knowledge graph, and the job report in Markdown "
                    "(export_results, what=report). Ask the user which formats."
                    + (
                        f" {pending} fact(s) still wait for a decision; they are left out "
                        "until someone decides."
                        if pending
                        else ""
                    )
                ),
                tier=2,
                impact="high" if ws.deliver_to == "local" else "medium",
                effort=1,
                who="run",
                reach=valid,
                tool="export_results",
                args={
                    "workspace": ws.name,
                    "destination": "local",
                    "what": "facts",
                    "format": "csv",
                },
                evidence={"valid_facts": valid, "needs_review_pending": pending},
            )
        )
    return steps


DETECTORS: tuple[Detector, ...] = (
    detect_g1,
    detect_g2,
    detect_g3,
    detect_g4,
    detect_run,
    detect_g5,
    detect_g6,
    detect_g7_facts,
    detect_g7_candidates,
    detect_g8,
    detect_g9,
    detect_g10,
    detect_g11,
    detect_g12,
    detect_g13,
    detect_g14,
    detect_g15,
    detect_g16,
)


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
    # "extract" keeps the run itself and its progress (tier 2) next to tiers 1, 3 and 4.
    extra: set[str] = {"flow", "G4"} if goal == "extract" else set()
    out = [s for s in steps if s.tier in tiers or s.signal in extra]
    if goal == "setup":
        out = [s for s in out if s.signal in ("setup", "G1", "G2")]
    if goal == "evaluate":
        out = [s for s in out if s.signal == "G14" or s.tier == 4]
    return out


# --------------------------------------------------------------------------- deliverables


def _has_candidates(ws: WorkspaceState | None) -> bool:
    return ws is not None and ws.review is not None and ws.review.candidates > 0


def _has_accepted(ws: WorkspaceState | None) -> bool:
    return ws is not None and ws.review is not None and ws.review.marks.get("accepted", 0) > 0


def _review_status(ws: WorkspaceState | None) -> Literal["ready", "partial", "unavailable"]:
    rv = ws.review if ws is not None else None
    if rv is None or not rv.candidates or rv.unmarked == rv.candidates:
        return "unavailable"
    return "ready" if rv.unmarked == 0 else "partial"


def deliverables(ws: WorkspaceState | None) -> list[Deliverable]:
    """FR-GDE-07: what can already be handed to people."""
    profile_ready = ws is not None and ws.ontology.status == "ok"
    previewed = ws is not None and ws.last_preview_profile_hash is not None
    job = ws.last_job if ws is not None else None
    finished = job is not None and job.status in ("succeeded", "partial")
    benchmarked = ws is not None and ws.benchmark is not None and ws.benchmark.runs_for_config > 0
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
            status="ready" if finished else ("partial" if previewed else "unavailable"),
            why="From the last extraction job."
            if finished
            else (
                "A preview covers a few documents."
                if previewed
                else "Run a preview or an extraction first."
            ),
            tool="get_job" if finished else "preview_extraction",
        ),
        Deliverable(
            id="facts-graph",
            title="Facts with evidence (Turtle / JSON-LD / CSV)",
            status=("ready" if job.status == "succeeded" else "partial")
            if finished and job
            else "unavailable",
            why="From the last extraction job." if finished else "No extraction job has run yet.",
            tool="export_results" if finished else "start_extraction_job",
        ),
        Deliverable(
            id="job-report",
            title="Extraction report (Markdown)",
            status="ready" if finished else "unavailable",
            why="From the last extraction job." if finished else "No extraction job has run yet.",
            tool="export_results" if finished else "start_extraction_job",
        ),
        Deliverable(
            id="candidate-list",
            title="New terms and synonyms (CSV / JSON)",
            status="ready" if _has_candidates(ws) else "unavailable",
            why="From the last extraction job."
            if _has_candidates(ws)
            else "Candidates come from an extraction job.",
            tool="export_results" if _has_candidates(ws) else "start_extraction_job",
        ),
        Deliverable(
            id="ontology-patch",
            title="Accepted vocabulary as an ontology patch (SKOS / Turtle)",
            status="ready" if _has_accepted(ws) else "unavailable",
            why="Accepted in review; no Lakeloom needed."
            if _has_accepted(ws)
            else "Accept candidates in review first.",
            tool="deliver_candidates_locally" if _has_accepted(ws) else "list_candidates",
        ),
        Deliverable(
            id="review-summary",
            title="What the specialist accepted or rejected",
            status=_review_status(ws),
            why="Decisions recorded so far."
            if _review_status(ws) != "unavailable"
            else "Nothing has been reviewed yet.",
            tool="list_candidates",
        ),
        Deliverable(
            id="benchmark-report",
            title="Measured quality on open benchmarks",
            status="ready" if benchmarked else "unavailable",
            why="A benchmark ran for this configuration."
            if benchmarked
            else "No benchmark has run for this configuration.",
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
