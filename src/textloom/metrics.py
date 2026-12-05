"""Prometheus metrics (NFR-OPS-01), without a client dependency.

Stages run in the worker, so the per-stage counters live there and are served by
``textloom worker --metrics-port``. The MCP server's ``/metrics`` exposes state gauges read
from the state store (jobs, document items and previews by status), which are the same for
every server replica. Text exposition format 0.0.4.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from typing import Any

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

_HELP: dict[str, tuple[str, str]] = {
    "textloom_stage_seconds_total": ("counter", "CPU seconds spent in each pipeline stage."),
    "textloom_stage_documents_total": ("counter", "Documents each pipeline stage processed."),
    "textloom_documents_total": ("counter", "Document items finished, by outcome."),
    "textloom_facts_total": ("counter", "Facts produced, by validation status."),
    "textloom_facts_rejected_total": ("counter", "Rejected facts, by violated rule."),
    "textloom_candidate_occurrences_total": ("counter", "Candidate occurrences produced."),
    "textloom_llm_tokens_total": ("counter", "LLM tokens used, by kind."),
    "textloom_previews_total": ("counter", "Pipeline previews finished, by status."),
}


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(labels: Iterable[tuple[str, str]]) -> str:
    body = ",".join(f'{k}="{_escape(v)}"' for k, v in labels)
    return "{" + body + "}" if body else ""


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(float(v))


class Registry:
    """Counters keyed by name and labels; thread safe (the HTTP thread renders)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}

    def inc(self, name: str, value: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + value

    def value(self, name: str, **labels: str) -> float:
        with self._lock:
            return self._values.get((name, tuple(sorted(labels.items()))), 0.0)

    def render(self) -> str:
        with self._lock:
            items = sorted(self._values.items())
        out: list[str] = []
        seen: set[str] = set()
        for (name, labels), v in items:
            if name not in seen:
                seen.add(name)
                kind, help_ = _HELP.get(name, ("counter", name))
                out += [f"# HELP {name} {help_}", f"# TYPE {name} {kind}"]
            out.append(f"{name}{_labels(labels)} {_num(v)}")
        return "\n".join(out) + "\n"


WORKER = Registry()


def record_document(ctx: Any, registry: Registry = WORKER) -> None:
    """Count one processed document from its pipeline context."""
    timings: Mapping[str, float] = ctx.timings
    for stage, seconds in timings.items():
        registry.inc("textloom_stage_seconds_total", seconds, stage=stage)
        registry.inc("textloom_stage_documents_total", stage=stage)
    registry.inc("textloom_documents_total", outcome="done")
    for f in ctx.facts:
        registry.inc("textloom_facts_total", status=f.status)
        if f.status == "rejected":
            registry.inc("textloom_facts_rejected_total", rule=f.violated_rule or "unknown")
    registry.inc("textloom_candidate_occurrences_total", float(len(ctx.candidates)))
    tokens: Mapping[str, int] = ctx.llm_tokens
    for kind, n in tokens.items():
        registry.inc("textloom_llm_tokens_total", float(n), kind=kind)


def gauges(rows: Mapping[str, Mapping[tuple[str, str], int]], version: str) -> str:
    """Render gauge families: ``{metric: {(label, value): count}}``."""
    out = [
        "# HELP textloom_info Textloom build information.",
        "# TYPE textloom_info gauge",
        f"textloom_info{_labels([('version', version)])} 1",
    ]
    for name, values in sorted(rows.items()):
        out += [f"# HELP {name} Current count from the state store.", f"# TYPE {name} gauge"]
        for (label, value), n in sorted(values.items()):
            out.append(f"{name}{_labels([(label, value)])} {n}")
    return "\n".join(out) + "\n"


def serve(port: int, registry: Registry = WORKER, host: str = "0.0.0.0") -> threading.Thread:  # noqa: S104
    """Serve ``/metrics`` from a daemon thread (the worker has no web server otherwise)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.split("?")[0] != "/metrics":
                self.send_error(404)
                return
            body = registry.render().encode()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return  # scrapes are not worth a log line

    httpd = ThreadingHTTPServer((host, port), Handler)
    thread = threading.Thread(target=httpd.serve_forever, name="metrics", daemon=True)
    thread.start()
    return thread
