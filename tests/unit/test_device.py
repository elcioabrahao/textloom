"""NFR-DEP-01: the torch device is configurable for the GPU worker image."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from textloom.config import LicencePolicy
from textloom.errors import ValidationError
from textloom.pipeline.runtime import ModelLoader, resolve_device


def test_nfr_dep_01_cpu_is_the_default_and_needs_no_torch() -> None:
    loader = ModelLoader(LicencePolicy(), Path("/nonexistent"))
    assert loader.device == "cpu"
    assert resolve_device("cuda") == "cuda"


@pytest.mark.parametrize(("available", "expected"), [(True, "cuda"), (False, "cpu")])
def test_nfr_dep_01_auto_uses_cuda_when_torch_sees_a_gpu(
    monkeypatch: pytest.MonkeyPatch, available: bool, expected: str
) -> None:
    fake = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: available))
    monkeypatch.setitem(sys.modules, "torch", fake)
    assert ModelLoader(LicencePolicy(), Path("/x"), device="auto").device == expected


def test_nfr_dep_01_unknown_device_is_a_typed_error() -> None:
    with pytest.raises(ValidationError) as err:
        resolve_device("tpu")
    assert "TEXTLOOM_DEVICE" in err.value.hint
