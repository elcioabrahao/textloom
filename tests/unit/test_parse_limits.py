"""FR-DOC-03, FR-DOC-08: formats, limits, needs_ocr; NFR-SEC-04 crash isolation."""

from __future__ import annotations

import pytest

from textloom.config import LicencePolicy, ParsingConfig
from textloom.documents import ParsedDocument, TextUnit, media_type_for
from textloom.errors import NeedsOcrError, UnsupportedFormatError, ValidationError
from textloom.stages import parse as parse_mod
from textloom.stages.parse import ParseFailedError, ParseLimits, parse_bytes


def _call(data: bytes, media_type: str, limits: ParseLimits | None = None) -> ParsedDocument:
    return parse_bytes(
        data,
        uri="mem:",
        sha256="0",
        media_type=media_type,
        parsing=ParsingConfig(timeout_seconds=30),
        limits=limits or ParseLimits(1000, 10),
        licences=LicencePolicy(),
    )


def test_fr_doc_03_unsupported_format_has_hint() -> None:
    with pytest.raises(UnsupportedFormatError) as err:
        media_type_for("s3://b/slides.pptx")
    assert ".pdf" in err.value.hint


def test_fr_doc_08_size_limit() -> None:
    with pytest.raises(ValidationError) as err:
        _call(b"x" * 2000, "text/plain")
    assert err.value.details["reason"] == "too_large"


def test_fr_doc_03_pdf_without_text_layer_needs_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = ParsedDocument(
        uri="u",
        sha256="0",
        media_type="application/pdf",
        parser="p",
        text="",
        units=[],
        pages=3,
        language=None,
    )
    monkeypatch.setattr(parse_mod, "_parse_isolated", lambda *a, **k: empty)  # pyright: ignore[reportUnknownLambdaType]
    with pytest.raises(NeedsOcrError):
        _call(b"%PDF", "application/pdf")


def test_fr_doc_08_page_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    unit = TextUnit(index=0, text="x" * 500, page=1, start=0, end=500)
    big = ParsedDocument(
        uri="u",
        sha256="0",
        media_type="application/pdf",
        parser="p",
        text="x" * 500,
        units=[unit],
        pages=50,
        language=None,
    )
    monkeypatch.setattr(parse_mod, "_parse_isolated", lambda *a, **k: big)  # pyright: ignore[reportUnknownLambdaType]
    with pytest.raises(ValidationError):
        _call(b"%PDF", "application/pdf")


def test_nfr_sec_04_parser_failure_is_contained() -> None:
    # Not a real PDF: the isolated parser fails, and the error is typed, not a crash.
    with pytest.raises((ParseFailedError, ValidationError)):
        _call(b"this is not a pdf", "application/pdf", ParseLimits(10**6, 10))


def test_nfr_sec_04_memory_limit_is_on_resident_memory(tmp_path) -> None:
    """The parent kills a child whose RSS passes the limit (RLIMIT_AS was unreliable)."""
    import sys

    hog = (
        "import time; b = bytearray(400 * 1024 * 1024); "
        "b[::4096] = b'x' * len(b[::4096]); time.sleep(30)"
    )
    r = parse_mod._run_watched(  # pyright: ignore[reportPrivateUsage]
        [sys.executable, "-c", hog], cwd=str(tmp_path), env={}, timeout=20, memory_limit_mb=150
    )
    assert r.reason == "memory"
    assert r.peak_rss_mb > 150
    ok = parse_mod._run_watched(  # pyright: ignore[reportPrivateUsage]
        [sys.executable, "-c", "print('{}')"],
        cwd=str(tmp_path),
        env={},
        timeout=20,
        memory_limit_mb=150,
    )
    assert ok.reason is None
    assert ok.stdout.strip() == "{}"
    slow = parse_mod._run_watched(  # pyright: ignore[reportPrivateUsage]
        [sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=str(tmp_path),
        env={},
        timeout=1,
        memory_limit_mb=1000,
    )
    assert slow.reason == "timeout"
