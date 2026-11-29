"""FR-DOC-01, -02, -04, -07: corpus registration and refresh."""

from __future__ import annotations

from pathlib import Path

import pytest

from textloom.core import corpora
from textloom.core.services import Services
from textloom.errors import ConflictError, ForbiddenError


def test_fr_doc_04_register_records_hash_size_type(services: Services, bucket: Path) -> None:
    res = corpora.register_corpus(services, "docs", [f"file://{bucket}/"], "tester")
    assert res.added == 5
    assert res.by_state == {"registered": 5}
    items, cursor = corpora.list_documents(services, "docs", None, 0, 2)
    assert len(items) == 2
    assert cursor is not None
    d = items[0]
    assert d["sha256"]
    assert len(d["sha256"]) == 64
    assert d["media_type"] == "text/plain"
    assert d["size"] > 0
    assert d["etag"]


def test_fr_doc_02_forbidden_uri_is_rejected(services: Services, tmp_path: Path) -> None:
    with pytest.raises(ForbiddenError):
        corpora.register_corpus(services, "x", [f"file://{tmp_path}/elsewhere/"], "t")


def test_conflicting_name(services: Services, bucket: Path) -> None:
    corpora.register_corpus(services, "docs", [f"file://{bucket}/"], "t")
    with pytest.raises(ConflictError):
        corpora.register_corpus(services, "docs", [f"file://{bucket}/"], "t")


def test_fr_doc_07_refresh_detects_added_changed_removed(services: Services, bucket: Path) -> None:
    corpora.register_corpus(services, "docs", [f"file://{bucket}/"], "t")
    (bucket / "06-new.txt").write_text("A new note about the Robusto.")
    (bucket / "01-vitolas.txt").write_text("Changed text about vitolas.")
    (bucket / "05-notes.txt").unlink()
    (bucket / "slides.pptx").write_bytes(b"pk")
    res = corpora.refresh_corpus(services, "docs", "t")
    assert (res.added, res.changed, res.removed, res.unchanged) == (2, 1, 1, 3)
    assert res.by_state == {"registered": 5, "removed": 1, "unsupported": 1}
    again = corpora.refresh_corpus(services, "docs", "t")
    assert (again.added, again.changed, again.removed) == (0, 0, 0)
    assert again.snapshot_hash == res.snapshot_hash


def test_fr_doc_08_too_large_is_recorded_per_document(make_settings, bucket: Path) -> None:
    s = make_settings()
    s.max_doc_mb = 0
    svc = Services.from_settings(s)
    res = corpora.register_corpus(svc, "docs", [f"file://{bucket}/"], "t")
    assert res.by_state == {"too_large": 5}


def test_g2_access_errors_are_recorded_not_raised(services: Services, bucket: Path) -> None:
    corpora.register_corpus(
        services, "docs", [f"file://{bucket}/01-vitolas.txt", f"file://{bucket}/"], "t"
    )
    (bucket / "01-vitolas.txt").unlink()
    res = corpora.refresh_corpus(services, "docs", "t")
    assert res.access_errors
    assert res.access_errors[0]["error"] == "not_found"
    assert res.by_state["registered"] == 4
