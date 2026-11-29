"""FR-DOC-02 / NFR-TST-06: the allowlist cannot be escaped."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from textloom.config import BucketConfig
from textloom.errors import ForbiddenError, ValidationError
from textloom.storage.allowlist import Allowlist, normalise


@pytest.fixture
def allowlist(tmp_path: Path) -> Allowlist:
    (tmp_path / "docs").mkdir()
    return Allowlist(
        (
            BucketConfig(name="local", uri=f"file://{tmp_path / 'docs'}/"),
            BucketConfig(name="s3", uri="s3://corp-docs/contracts/"),
        )
    )


def test_fr_doc_02_inside_prefix_is_allowed(allowlist: Allowlist, tmp_path: Path) -> None:
    bucket, norm = allowlist.bucket_for(f"file://{tmp_path / 'docs' / 'a.txt'}")
    assert bucket.name == "local"
    assert norm.path.endswith("/docs/a.txt")
    assert allowlist.bucket_for("s3://corp-docs/contracts/2026/x.pdf")[0].name == "s3"


@pytest.mark.parametrize(
    "uri",
    [
        "s3://corp-docs/contracts/../hr/salaries.pdf",
        "s3://corp-docs/contracts-old/x.pdf",
        "s3://other-bucket/contracts/x.pdf",
        "gs://corp-docs/contracts/x.pdf",
        "s3://corp-docs/",
    ],
)
def test_fr_doc_02_outside_prefix_is_forbidden(allowlist: Allowlist, uri: str) -> None:
    with pytest.raises(ForbiddenError) as err:
        allowlist.check(uri)
    assert err.value.hint


def test_fr_doc_02_file_traversal_and_symlink_escape(allowlist: Allowlist, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    with pytest.raises(ForbiddenError):
        allowlist.check(f"file://{tmp_path / 'docs'}/../secret.txt")
    link = tmp_path / "docs" / "link.txt"
    os.symlink(secret, link)
    with pytest.raises(ForbiddenError):
        allowlist.check(f"file://{link}")


@pytest.mark.parametrize(
    "uri",
    [
        "http://example.com/x.pdf",
        "ftp://h/x",
        "file://remote-host/etc/passwd",
        "s3://b/k?versionId=1",
        "s3:///nobucket",
        "s3://b/k\nx",
    ],
)
def test_fr_doc_02_bad_uris_are_validation_errors(allowlist: Allowlist, uri: str) -> None:
    with pytest.raises(ValidationError):
        allowlist.check(uri)


def test_normalise_keeps_trailing_slash_for_prefixes() -> None:
    assert str(normalise("s3://b/a//b/")) == "s3://b/a/b/"
    assert str(normalise("s3://b/a/./c")) == "s3://b/a/c"
