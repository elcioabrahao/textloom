"""Benchmark tools: ``run_benchmark`` (two-call confirm) and ``compare_runs`` (FR-EVAL-01..06,
guide signal G14). Runs are executed by the worker, like extraction jobs."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, ToolAnnotations

from textloom.core import confirm
from textloom.core.services import Services, new_id
from textloom.errors import NotFoundError, ValidationError
from textloom.evaluation.harness import SYSTEMS, config_hash
from textloom.server.auth import require_scope
from textloom.server.results import ok, typed_errors
from textloom.state.db import audit
from textloom.state.models import BenchmarkRun

_KEYS = (
    "p",
    "r",
    "f1",
    "oc",
    "sh",
    "oh",
    "cpu_seconds_per_1000",
    "p95_seconds",
    "llm_usd_per_1000",
)


def register(server: MCPServer[Any], services: Services) -> None:
    @server.tool(
        name="run_benchmark",
        title="Measure quality on a benchmark",
        description=(
            "Queue a benchmark run of one system (rules, hybrid, hybrid+adjudicator, llm-only) "
            "on Text2KGBench (`subset`: ci = 203 sentences, full = all test sentences); a "
            "worker runs it through the normal pipeline. Two calls: the first returns what "
            "will run (and whether an LLM provider will be billed) with a confirm_token. "
            "Side effects: CPU time on workers; LLM tokens for the LLM systems."
        ),
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=True,
        ),
    )
    @typed_errors
    async def run_benchmark(
        system: str = "hybrid",
        subset: str = "ci",
        benchmark: str = "text2kgbench",
        confirm_token: str | None = None,
    ) -> CallToolResult:
        principal = require_scope("textloom:run")
        if benchmark != "text2kgbench" or system not in SYSTEMS or subset not in ("ci", "full"):
            raise ValidationError(
                "unknown benchmark, system or subset",
                hint=f"benchmark text2kgbench; system one of {list(SYSTEMS)}; subset ci|full.",
            )
        llm = system in ("llm-only", "hybrid+adjudicator")
        if system == "hybrid+adjudicator" and not services.settings.adjudicator_provider:
            raise ValidationError(
                f"{system} needs an adjudicator, and none is configured",
                hint="An operator sets TEXTLOOM_ADJUDICATOR_PROVIDER (jev or openrouter).",
            )
        args = {"system": system, "subset": subset, "benchmark": benchmark}
        if confirm_token is None:
            token = confirm.issue("run_benchmark", args, {})
            return ok(
                f"Preview: {system} on Text2KGBench ({subset}); LLM billed: "
                f"{'yes' if llm else 'no'}. Ask the user, then call again with "
                "confirm_token.",
                {"preview": {**args, "llm": llm}, "confirm_token": token, "confirmed": False},
            )
        confirm.verify(confirm_token, "run_benchmark", args, {})
        run_id = new_id("bench")
        with services.db.session() as s:
            s.add(
                BenchmarkRun(
                    id=run_id,
                    benchmark=benchmark,
                    subset=subset,
                    system=system,
                    config_hash=config_hash(system),
                )
            )
            audit(s, principal.id, "run_benchmark", run_id, **args)
        return ok(
            f"Queued benchmark run **{run_id}**; a worker will run it.",
            {"run": run_id, "confirmed": True},
            "next: check the result later with compare_runs or get_next_steps",
        )

    @server.tool(
        name="compare_runs",
        title="Compare two benchmark runs",
        description=(
            "Metrics of two benchmark runs side by side (precision, recall, F1, "
            "conformance, hallucination, cost, latency) and the differences. "
            "Read-only."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    @typed_errors
    async def compare_runs(run_a: str, run_b: str) -> CallToolResult:
        require_scope("textloom:read")
        with services.db.session() as s:
            a, b = s.get(BenchmarkRun, run_a), s.get(BenchmarkRun, run_b)
        if a is None or b is None:
            raise NotFoundError("unknown benchmark run", hint="Use ids from run_benchmark.")
        rows: list[dict[str, Any]] = []
        for k in _KEYS:
            va, vb = a.metrics.get(k), b.metrics.get(k)
            delta = (
                round(vb - va, 4)
                if isinstance(va, int | float) and isinstance(vb, int | float)
                else None
            )
            rows.append({"metric": k, "a": va, "b": vb, "delta": delta})
        md = "\n".join(
            [
                f"| metric | {a.system} ({a.id}) | {b.system} ({b.id}) | Δ |",
                "| --- | --- | --- | --- |",
            ]
            + [f"| {r['metric']} | {r['a']} | {r['b']} | {r['delta']} |" for r in rows]
        )
        return ok(md, {"a": a.id, "b": b.id, "status": [a.status, b.status], "rows": rows})

    _ = (run_benchmark, compare_runs)
