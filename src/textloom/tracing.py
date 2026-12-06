"""OpenTelemetry traces (NFR-OPS-01, ADR 0030), optional and off by default.

Install the ``otel`` extra and set ``OTEL_EXPORTER_OTLP_ENDPOINT`` (or
``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT``): ``textloom serve`` and ``textloom worker`` then
export spans over OTLP/HTTP with the standard ``OTEL_*`` variables (service name, headers,
sampling). Without the extra or the endpoint, every call here is a cheap no-op.

Spans: one per MCP tool call (``mcp.tool``), per job document in the worker
(``job.document``, continuing the trace of the call that started the job through a W3C
``traceparent`` stored with the job), per parse and pipeline stage (``pipeline.stage``), per
Lakeloom call and per LLM call. Attributes hold identifiers, counts and outcomes only: never
document text, labels from documents or secrets (NFR-SEC-05).
"""

from __future__ import annotations

import os
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import Any

_TRACER_NAME = "textloom"
_configured = False
AttrValue = str | int | float | bool


def _endpoint_set() -> bool:
    return bool(
        os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    )


def configure(service: str, version: str) -> bool:
    """Install an OTLP/HTTP exporter when an endpoint is set and the SDK is installed.

    Returns whether traces are exported. ``OTEL_SERVICE_NAME`` overrides ``service``.
    """
    global _configured
    if _configured:
        return True
    if not _endpoint_set() or os.environ.get("OTEL_SDK_DISABLED", "").lower() == "true":
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        return False
    name = os.environ.get("OTEL_SERVICE_NAME") or service
    provider = TracerProvider(
        resource=Resource.create({"service.name": name, "service.version": version})
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    _configured = True
    return True


def _clean(attrs: Mapping[str, Any]) -> dict[str, AttrValue]:
    return {
        f"textloom.{k}" if "." not in k else k: v
        for k, v in attrs.items()
        if isinstance(v, str | int | float | bool)
    }


@contextmanager
def span(name: str, **attrs: Any) -> Generator[Any]:
    """A span named ``name``; exceptions are recorded and re-raised. No-op without the API."""
    try:
        from opentelemetry import trace
    except ImportError:
        yield None
        return
    tracer = trace.get_tracer(_TRACER_NAME)
    with tracer.start_as_current_span(name, attributes=_clean(attrs)) as current:
        yield current


def set_attributes(current: Any, **attrs: Any) -> None:
    if current is not None:
        current.set_attributes(_clean(attrs))


def carrier() -> dict[str, str]:
    """The current trace context as W3C headers, to store with a job."""
    try:
        from opentelemetry import propagate
    except ImportError:
        return {}
    out: dict[str, str] = {}
    propagate.inject(out)
    return out


@contextmanager
def continued(headers: Mapping[str, str] | None) -> Generator[None]:
    """Continue a trace from stored W3C headers (a job started by a tool call)."""
    if not headers:
        yield
        return
    try:
        from opentelemetry import context, propagate
    except ImportError:
        yield
        return
    token = context.attach(propagate.extract(dict(headers)))
    try:
        yield
    finally:
        context.detach(token)
