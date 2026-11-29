"""FR-AGT-07 (CLI), FR-LIC-01/02 (model registry)."""

from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from tests.conftest import DOCS, SLICE, SLICE_SHAPES
from textloom.cli import app
from textloom.config import LicencePolicy
from textloom.errors import LicenceBlockedError, NotFoundError
from textloom.models_registry import REGISTRY, registry_report, require_model

runner = CliRunner()


def test_fr_agt_07_compile_profile_cli_is_deterministic() -> None:
    args = ["compile-profile", str(SLICE), "--shapes", str(SLICE_SHAPES)]
    a, b = runner.invoke(app, args), runner.invoke(app, args)
    assert a.exit_code == 0, a.output
    assert json.loads(a.output)["profile_hash"] == json.loads(b.output)["profile_hash"]


def test_fr_agt_07_parse_cli() -> None:
    r = runner.invoke(app, ["parse", str(DOCS / "03-curing.txt")])
    assert r.exit_code == 0, r.output
    doc = json.loads(r.output)
    assert doc["pages"] == 2
    assert doc["units"][0]["start"] == 0


def test_fr_agt_07_cli_error_has_hint(tmp_path) -> None:
    r = runner.invoke(app, ["parse", str(tmp_path / "x.pptx")])
    assert r.exit_code != 0


def test_fr_lic_01_registry_entries_are_complete() -> None:
    for e in REGISTRY:
        # A Hub commit SHA, or the exact version of a pinned package (spaCy pipelines).
        assert re.fullmatch(r"[0-9a-f]{40}|\d+\.\d+\.\d+", e.revision), e.key
        assert e.licence
        assert e.licence_source.startswith("https://")
        assert e.verified_on


def test_fr_lic_02_default_policy_blocks_non_permissive() -> None:
    policy = LicencePolicy()
    report = {m["key"]: m for m in registry_report(policy)}
    assert report["docling-layout-heron"]["allowed"] is True
    assert report["docling-tableformer"]["allowed"] is False  # CDLA-Permissive-2.0: opt-in
    with pytest.raises(LicenceBlockedError) as err:
        require_model("docling-tableformer", policy)
    assert "opt_in" in err.value.hint
    opted = LicencePolicy(opt_in=("CDLA-Permissive-2.0",))
    assert require_model("docling-tableformer", opted)
    assert {m["key"]: m for m in registry_report(opted)}["docling-tableformer"]["opt_in"]
    assert not LicencePolicy().is_allowed("CC-BY-NC-4.0")
    with pytest.raises(NotFoundError):
        require_model("gliner_base", policy)
