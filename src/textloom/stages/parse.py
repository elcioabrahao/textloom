"""Parse stage (FR-DOC-03, FR-DOC-05, FR-DOC-08, NFR-SEC-04).

TXT/MD are parsed in-process by pure Python. PDF/DOCX go to Docling in a separate process with
a timeout and (where the OS supports it) a memory limit; a crash or timeout marks the document
failed and never fails a job.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from textloom.config import LicencePolicy, ParsingConfig
from textloom.documents import TEXT_MEDIA_TYPES, ParsedDocument
from textloom.errors import (
    NeedsOcrError,
    TextloomError,
    UpstreamUnavailableError,
    ValidationError,
)
from textloom.models_registry import require_model
from textloom.stages.parse_text import parse_text

_log = logging.getLogger("textloom.parse")
# The child must import this same textloom, wherever it is installed from.
_PKG_ROOT = str(Path(__file__).resolve().parents[2])


class ParseFailedError(ValidationError):
    """A document that could not be parsed (recorded per document)."""


@dataclass(frozen=True, slots=True)
class ParseLimits:
    max_bytes: int
    max_pages: int


def parse_bytes(
    data: bytes,
    *,
    uri: str,
    sha256: str,
    media_type: str,
    parsing: ParsingConfig,
    limits: ParseLimits,
    licences: LicencePolicy,
) -> ParsedDocument:
    if len(data) > limits.max_bytes:
        raise ValidationError(
            f"{uri} is larger than the limit of {limits.max_bytes // (1024 * 1024)} MB",
            hint="Split the document or ask the operator to raise TEXTLOOM_MAX_DOC_MB.",
            details={"reason": "too_large"},
        )
    if media_type in TEXT_MEDIA_TYPES:
        doc = parse_text(data, uri=uri, sha256=sha256, media_type=media_type)
    else:
        if media_type == "application/pdf" and parsing.pdf_pipeline == "standard":
            require_model("docling-layout-heron", licences)
        doc = _parse_isolated(data, uri=uri, sha256=sha256, media_type=media_type, parsing=parsing)
    if doc.pages is not None and doc.pages > limits.max_pages:
        raise ValidationError(
            f"{uri} has {doc.pages} pages, above the limit of {limits.max_pages}",
            hint="Split the document or ask the operator to raise TEXTLOOM_MAX_PAGES.",
            details={"reason": "too_large"},
        )
    if media_type == "application/pdf":
        chars = sum(len(u.text) for u in doc.units)
        if chars < parsing.needs_ocr_min_chars_per_page * max(doc.pages or 1, 1):
            raise NeedsOcrError(
                f"{uri} has no usable text layer",
                hint="Scanned PDFs need OCR, planned for v2; provide a PDF with a text layer.",
            )
    return doc


def _parse_isolated(
    data: bytes, *, uri: str, sha256: str, media_type: str, parsing: ParsingConfig
) -> ParsedDocument:
    suffix = ".pdf" if media_type == "application/pdf" else ".docx"
    with tempfile.TemporaryDirectory(prefix="textloom-parse-") as tmp:
        doc_path = Path(tmp) / f"document{suffix}"
        doc_path.write_bytes(data)
        req_path = Path(tmp) / "request.json"
        req_path.write_text(
            json.dumps(
                {
                    "path": str(doc_path),
                    "uri": uri,
                    "sha256": sha256,
                    "media_type": media_type,
                    "pdf_pipeline": parsing.pdf_pipeline,
                    "memory_limit_mb": parsing.memory_limit_mb,
                }
            ),
            encoding="utf-8",
        )
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                p for p in (_PKG_ROOT, os.environ.get("PYTHONPATH")) if p
            ),
        }
        try:
            proc = subprocess.run(  # noqa: S603 - fixed argv: this interpreter + our module
                [sys.executable, "-m", "textloom.stages.parse_worker", str(req_path)],
                capture_output=True,
                text=True,
                timeout=parsing.timeout_seconds,
                check=False,
                cwd=tmp,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise ParseFailedError(
                f"parsing {uri} took longer than {parsing.timeout_seconds:.0f} s",
                hint="The document may be very large or malformed; the operator can raise "
                "parsing.timeout_seconds.",
                details={"reason": "timeout"},
            ) from exc
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    if proc.returncode != 0 or not lines:
        tail = proc.stderr.strip().splitlines()[-1:] if proc.stderr else []
        _log.warning("parser crashed on %s (exit %s): %s", uri, proc.returncode, tail)
        raise ParseFailedError(
            f"the parser crashed on {uri} (exit code {proc.returncode})",
            hint="The document may be malformed; other documents are not affected.",
            details={"reason": "crash"},
        )
    payload = json.loads(lines[-1])
    if not payload.get("ok"):
        if payload.get("error") == "missing_dependency":
            raise UpstreamUnavailableError(
                "the PDF/DOCX parser (Docling) is not installed here",
                hint="Install the worker extra: uv sync --extra nlp (textloom-kg[nlp]).",
            )
        raise ParseFailedError(
            f"cannot parse {uri}: {payload.get('message')}",
            hint="The document may be malformed or protected; other documents are not affected.",
            details={"reason": payload.get("error")},
        )
    return ParsedDocument.model_validate(payload["document"])


class ParseStage:
    """Stage descriptor registered under the ``textloom.stages`` entry point (FR-EXT-01)."""

    name: ClassVar[str] = "parse"
    inputs: ClassVar[tuple[str, ...]] = ("document_bytes",)
    outputs: ClassVar[tuple[str, ...]] = ("parsed_document",)
    models: ClassVar[tuple[str, ...]] = ()  # native pipeline: no models
    optional_models: ClassVar[tuple[str, ...]] = ("docling-layout-heron",)
    needs_gpu: ClassVar[bool] = False
    licence: ClassVar[str] = "MIT (Docling code)"


__all__ = ["ParseFailedError", "ParseLimits", "ParseStage", "TextloomError", "parse_bytes"]
