"""FR-GDE-01..09: stage detection, every M0 signal, ranking, goals, deliverables."""

from __future__ import annotations

import itertools
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from textloom.config import GuideThresholds
from textloom.core.next_steps import (
    CorpusState,
    LanguageState,
    OntologyState,
    SetupState,
    Step,
    WorkspaceState,
    detect_g1,
    detect_g2,
    detect_g10,
    detect_g11,
    detect_stage,
    filter_goal,
    next_hint,
    next_steps,
    rank,
)

T = GuideThresholds()
QUALITY_OK: dict[str, Any] = {
    "classes_without_label": {"count": 0, "sample": []},
    "classes_without_definition": {"count": 0, "sample": []},
    "object_properties_without_domain_range": {"count": 0, "sample": []},
    "ambiguous_labels": {"count": 0, "sample": {}},
}


def ws(**kw: Any) -> WorkspaceState:
    base: dict[str, Any] = {
        "id": "ws_1",
        "name": "w",
        "preset": "balanced",
        "pipeline_hash": "P",
        "corpus": CorpusState(id="c", name="docs", documents={"registered": 5}),
        "ontology": OntologyState(
            source="s", kind="file", status="ok", profile_hash="H", quality=QUALITY_OK
        ),
        # The language question is answered (English only); G15 has its own tests.
        "languages": LanguageState(multilingual=False),
        "deliver_to": "local",
    }
    base.update(kw)
    return WorkspaceState(**base)


def test_fr_gde_02_stages() -> None:
    assert detect_stage(None) == "setup"
    assert (
        detect_stage(ws(ontology=OntologyState(source="s", kind="file", status="failed")))
        == "setup"
    )
    assert detect_stage(ws(corpus=CorpusState(id="c", name="d", documents={}))) == "setup"
    assert detect_stage(ws()) == "calibrate"
    previewed = ws(last_preview_profile_hash="H", last_preview_pipeline_hash="P")
    assert detect_stage(previewed) == "extract"
    assert detect_stage(previewed.model_copy(update={"pipeline_hash": "P2"})) == "calibrate"


def test_fr_gde_05_g1_ontology_failed() -> None:
    assert detect_g1(ws(), T) == []
    failed = ws(
        ontology=OntologyState(
            source="s",
            kind="git",
            status="failed",
            error_code="validation_error",
            error="bad turtle",
        )
    )
    [step] = detect_g1(failed, T)
    assert (step.tier, step.who, step.actionable) == (1, "operator", False)
    transient = ws(
        ontology=OntologyState(
            source="s", kind="lakeloom", status="failed", error_code="upstream_unavailable"
        )
    )
    [step] = detect_g1(transient, T)
    assert step.actionable
    assert step.tool == "load_ontology"


def test_fr_gde_05_g2_access_errors_and_empty_corpus() -> None:
    bad = ws(
        corpus=CorpusState(
            id="c",
            name="d",
            documents={"registered": 1},
            access_errors=[{"uri": "s3://x/", "error": "forbidden"}],
        )
    )
    [step] = detect_g2(bad, T)
    assert step.id == "G2-corpus-access"
    assert not step.actionable
    assert step.who == "operator"
    empty = ws(corpus=CorpusState(id="c", name="d", documents={"unsupported": 2}))
    [step] = detect_g2(empty, T)
    assert step.tool == "refresh_corpus"


def test_fr_gde_05_g10_preview_after_change() -> None:
    [step] = detect_g10(ws(), T)
    assert step.tool == "preview_extraction"
    assert step.args == {"workspace": "w", "limit": 3}
    assert detect_g10(ws(last_preview_profile_hash="H", last_preview_pipeline_hash="P"), T) == []
    [step] = detect_g10(ws(last_preview_profile_hash="OLD", last_preview_pipeline_hash="P"), T)
    assert step.evidence["first_preview"] is False


def test_fr_gde_05_g11_weak_guidance() -> None:
    assert detect_g11(ws(), T) == []
    q = {
        **QUALITY_OK,
        "object_properties_without_domain_range": {"count": 1, "sample": ["om:relatedTo"]},
        "ambiguous_labels": {"count": 1, "sample": {"pyramid": ["a", "b"]}},
    }
    steps = {
        s.id: s
        for s in detect_g11(
            ws(
                ontology=OntologyState(
                    source="s", kind="file", status="ok", profile_hash="H", quality=q
                )
            ),
            T,
        )
    }
    assert set(steps) == {"G11-domain-range", "G11-ambiguous"}
    assert steps["G11-ambiguous"].args["overrides"] == {"stop_terms": ["pyramid"]}
    lakeloom = detect_g11(
        ws(
            ontology=OntologyState(
                source="s", kind="lakeloom", status="ok", model="cigars", quality=q
            )
        ),
        T,
    )
    dr = next(s for s in lakeloom if s.id == "G11-domain-range")
    assert dr.tool == "lakeloom:get_next_steps"
    assert dr.args == {"model": "cigars"}
    # FR-GDE-09: thresholds are configurable
    assert (
        detect_g11(
            ws(ontology=OntologyState(source="s", kind="file", status="ok", quality=q)),
            GuideThresholds(g11_min_issues=5, g11_ambiguous_min=5),
        )
        == []
    )


def test_fr_gde_01_setup_steps_in_order() -> None:
    empty = SetupState(
        configured_sources=[{"name": "cigars", "kind": "file"}], allowed_buckets=["file:///b/"]
    )
    r = next_steps(None, empty)
    assert r.stage == "setup"
    assert [s.tool for s in r.steps] == ["load_ontology", "register_corpus"]
    ready = empty.model_copy(
        update={
            "loaded_sources": [OntologyState(source="cigars", kind="file", status="ok")],
            "corpora": [CorpusState(id="c", name="docs", documents={"registered": 1})],
        }
    )
    r = next_steps(None, ready)
    assert r.steps[0].tool == "create_workspace"
    assert r.steps[0].args == {
        "name": "docs-cigars",
        "corpus": "docs",
        "ontology_source": "cigars",
        "preset": "balanced",
    }
    nothing = next_steps(None, SetupState())
    assert all(not s.actionable for s in nothing.steps)


def test_fr_gde_04_create_workspace_suggests_the_newest_unused_corpus() -> None:
    """Found in the compose smoke run: the hint after register_corpus named an older corpus."""
    state = SetupState(
        configured_sources=[{"name": "cigars", "kind": "file"}],
        allowed_buckets=["file:///b/"],
        loaded_sources=[OntologyState(source="cigars", kind="file", status="ok")],
        corpora=[
            CorpusState(id="c1", name="old", documents={"registered": 1}),
            CorpusState(id="c2", name="used", documents={"registered": 1}),
            CorpusState(id="c3", name="new", documents={"registered": 1}),
        ],
        workspaces=[{"id": "w", "name": "w", "corpus_id": "c2"}],
    )
    step = next(s for s in next_steps(None, state).steps if s.tool == "create_workspace")
    assert step.args["corpus"] == "new"
    all_used = state.model_copy(
        update={
            "workspaces": [
                {"id": f"w{i}", "name": f"w{i}", "corpus_id": f"c{i}"} for i in (1, 2, 3)
            ]
        }
    )
    assert not any(s.tool == "create_workspace" for s in next_steps(None, all_used).steps)


def _step(i: int, tier: int, actionable: bool, impact: str, effort: int, reach: int) -> Step:
    return Step(
        id=f"X{i:02d}",
        signal="x",
        title="t",
        why="w",
        tier=tier,
        impact=impact,  # type: ignore[arg-type]
        effort=effort,
        who="run",
        reach=reach,
        tool="t",
        actionable=actionable,
    )


steps_strategy = st.lists(
    st.builds(
        _step,
        st.integers(0, 99),
        st.integers(1, 4),
        st.booleans(),
        st.sampled_from(["high", "medium", "low"]),
        st.integers(1, 3),
        st.integers(0, 50),
    ),
    max_size=12,
    unique_by=lambda s: s.id,
)


@given(steps_strategy, st.randoms(use_true_random=False))
def test_fr_gde_04_ranking_is_deterministic(steps: list[Step], rnd: Any) -> None:
    shuffled = list(steps)
    rnd.shuffle(shuffled)
    assert rank(steps) == rank(shuffled)
    ranked = rank(steps)
    for a, b in itertools.pairwise(ranked):
        assert a.tier <= b.tier
        if a.tier == b.tier and a.actionable == b.actionable:
            assert a.score >= b.score - 1e-9


def test_fr_gde_04_lower_tier_always_wins() -> None:
    low = _step(1, 4, True, "high", 1, 50)
    high = _step(2, 1, False, "low", 3, 0)
    assert rank([low, high])[0] is high


def test_fr_gde_06_goal_filters_tiers() -> None:
    steps = [
        _step(1, 1, True, "high", 1, 1),
        _step(2, 2, True, "high", 1, 1),
        _step(3, 3, True, "high", 1, 1),
        _step(4, 4, True, "high", 1, 1),
    ]
    assert {s.tier for s in filter_goal(steps, "extract")} == {1, 3, 4}
    assert {s.tier for s in filter_goal(steps, "review")} == {1, 2}
    assert {s.tier for s in filter_goal(steps, "evaluate")} == {4}


def test_fr_gde_07_deliverables_and_fr_gde_10_hint() -> None:
    r = next_steps(ws(), SetupState())
    status = {d.id: d.status for d in r.deliverables}
    assert status["ontology-quality-report"] == "ready"
    assert status["facts-graph"] == "unavailable"
    assert next_hint(r).startswith("next: Try the reading")
    previewed = next_steps(
        ws(last_preview_profile_hash="H", last_preview_pipeline_hash="P"), SetupState()
    )
    assert {d.id: d.status for d in previewed.deliverables}["coverage-report"] == "partial"


def test_fr_gde_08_unavailable_sources_are_listed() -> None:
    r = next_steps(None, SetupState(), unavailable=["lakeloom", "lakeloom"])
    assert r.unavailable == ["lakeloom"]


def test_fr_gde_01_limit() -> None:
    q = {
        **QUALITY_OK,
        "classes_without_definition": {"count": 3, "sample": []},
        "object_properties_without_domain_range": {"count": 1, "sample": []},
        "ambiguous_labels": {"count": 1, "sample": {"x": ["a", "b"]}},
    }
    w = ws(
        ontology=OntologyState(source="s", kind="file", status="ok", profile_hash="H", quality=q)
    )
    assert len(next_steps(w, SetupState(), limit=2).steps) == 2
    assert len(next_steps(w, SetupState(), limit=10).steps) == 4


def test_fr_gde_05_g11_short_labels() -> None:
    q = {**QUALITY_OK, "unmatchable_labels": {"count": 1, "sample": {"x/A Size": ["A"]}}}
    w = ws(ontology=OntologyState(source="s", kind="file", status="ok", quality=q))
    [step] = detect_g11(w, T)
    assert step.id == "G11-short-labels"
    assert step.tool == "update_workspace"


# ----------------------------------------------------------------------------- M1 signals

from textloom.core.next_steps import (  # noqa: E402
    BenchmarkState,
    JobState,
    detect_g3,
    detect_g4,
    detect_g7_facts,
    detect_g9,
    detect_g12,
    detect_g13,
    detect_g14,
    detect_run,
)


def job(**kw: Any) -> JobState:
    base: dict[str, Any] = {
        "id": "job_1",
        "status": "succeeded",
        "profile_hash": "H",
        "pipeline_hash": "P",
        "documents": 10,
    }
    base.update(kw)
    return JobState(**base)


DONE = {"last_preview_profile_hash": "H", "last_preview_pipeline_hash": "P"}


def test_fr_gde_02_stages_after_jobs() -> None:
    assert detect_stage(ws(**DONE, active_job=job(status="running"))) == "extract"
    assert detect_stage(ws(**DONE, last_job=job(facts={"valid": 3}))) == "maintain"
    assert detect_stage(ws(**DONE, last_job=job(facts={"needs_review": 2}))) == "review"
    assert detect_stage(ws(**DONE, last_job=job(status="failed"))) == "extract"
    # A job with an older profile does not count as current: preview again, then run.
    assert detect_stage(ws(last_job=job(profile_hash="OLD"))) == "calibrate"


def test_flow_run_extraction_after_preview() -> None:
    [step] = detect_run(ws(**DONE), T)
    assert step.tool == "start_extraction_job"
    assert detect_run(ws(), T) == []  # preview first
    assert detect_run(ws(**DONE, last_job=job()), T) == []


def test_fr_gde_05_g3_failed_documents() -> None:
    assert detect_g3(ws(last_job=job(failed=1)), T) == []  # 10%: at the threshold
    steps = detect_g3(ws(last_job=job(failed=3)), T)
    assert [s.tool for s in steps] == ["get_job", "start_extraction_job"]
    assert steps[1].args == {"workspace": "w", "only_failed": True}


def test_fr_gde_05_g4_running() -> None:
    [step] = detect_g4(ws(active_job=job(status="running")), T)
    assert (step.tier, step.tool) == (2, "get_job")


def test_fr_gde_05_g7_facts_needing_review() -> None:
    [step] = detect_g7_facts(ws(**DONE, last_job=job(facts={"needs_review": 4})), T)
    assert step.args == {"workspace": "w", "status": "needs_review"}
    assert step.reach == 4


def test_fr_gde_05_g9_changes_since_last_job() -> None:
    steps = detect_g9(ws(last_job=job(), changed_documents=2, hours_since_refresh=30.0), T)
    assert [s.id for s in steps] == ["G9-refresh", "G9-process-delta"]
    assert detect_g9(ws(last_job=job(), hours_since_refresh=1.0), T) == []


def test_fr_gde_05_g12_documents_without_facts() -> None:
    [step] = detect_g12(ws(**DONE, last_job=job(documents_without_facts=8)), T)
    assert step.args["preset"] == "recall"
    assert detect_g12(ws(**DONE, last_job=job(documents_without_facts=2)), T) == []


def test_fr_gde_05_g13_rejections_by_property() -> None:
    p = "http://x/Vitola.lengthInches"
    j = job(
        facts_by_predicate={p: 5}, rejected_by_predicate={p: 4}, rejected_by_rule={f"domain:{p}": 4}
    )
    [step] = detect_g13(ws(**DONE, last_job=j), T)
    assert step.args == {"workspace": "w", "status": "rejected", "property": p}
    assert step.evidence["rules"] == {f"domain:{p}": 4}
    assert "`Vitola.lengthInches`" in step.title  # two properties never share a title
    assert "4 of 5" in step.title


def test_fr_gde_05_g14_benchmark() -> None:
    [step] = detect_g14(ws(benchmark=BenchmarkState()), T)
    assert step.tool == "run_benchmark"
    reg = BenchmarkState(
        runs_for_config=2, regression={"drop": 0.05, "args": {"run_a": "a", "run_b": "b"}}
    )
    [step] = detect_g14(ws(benchmark=reg), T)
    assert (step.tool, step.args) == ("compare_runs", {"run_a": "a", "run_b": "b"})


def test_fr_gde_06_extract_goal_keeps_the_run_step() -> None:
    r = next_steps(ws(**DONE), SetupState(), goal="extract")
    assert r.steps[0].id == "X1-run-extraction"
