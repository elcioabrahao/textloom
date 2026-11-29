"""Model registry (FR-LIC-01, FR-LIC-02, ADR 0003).

Every model a stage may load is listed here with its Hub ID, pinned revision, licence, where
the licence was read, size and GPU need. A stage asks :func:`require_model` before loading; a
model whose licence the policy does not allow raises ``licence_blocked``.

Adding an entry requires reading the licence on the model card or repository and adding the
model to ``THIRD_PARTY.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from textloom.config import LicencePolicy
from textloom.errors import LicenceBlockedError, NotFoundError


@dataclass(frozen=True, slots=True)
class ModelEntry:
    key: str
    hub_id: str
    revision: str
    licence: str
    licence_source: str
    verified_on: str
    size_mb: int
    gpu: Literal["no", "optional", "required"]
    used_by: str


REGISTRY: tuple[ModelEntry, ...] = (
    ModelEntry(
        key="docling-layout-heron",
        hub_id="docling-project/docling-layout-heron",
        revision="8f39ad3c0b4c58e9c2d2c84a38465abf757272d8",
        licence="Apache-2.0",
        licence_source=(
            "https://huggingface.co/docling-project/docling-layout-heron (card metadata)"
        ),
        verified_on="2026-11-29",
        size_mb=170,
        gpu="optional",
        used_by="parse (pdf_pipeline=standard)",
    ),
    ModelEntry(
        key="docling-tableformer",
        hub_id="docling-project/docling-models",
        revision="2199320848bb9a8a519d22e4b528185a4f9a6f64",
        licence="Apache-2.0 AND CDLA-Permissive-2.0",
        licence_source="https://huggingface.co/docling-project/docling-models (card metadata)",
        verified_on="2026-11-29",
        size_mb=350,
        gpu="optional",
        used_by="parse (pdf_pipeline=standard, tables)",
    ),
)


def get_model(key: str) -> ModelEntry:
    for entry in REGISTRY:
        if entry.key == key:
            return entry
    raise NotFoundError(
        f"model {key!r} is not in the model registry",
        hint="Only registered models may be loaded; see THIRD_PARTY.md and ADR 0003.",
    )


def require_model(key: str, policy: LicencePolicy) -> ModelEntry:
    """Return the entry if its licence is allowed, else raise ``licence_blocked``."""
    entry = get_model(key)
    if not policy.is_allowed(entry.licence):
        raise LicenceBlockedError(
            f"model {entry.hub_id} has licence {entry.licence}, which this server does not allow",
            hint=(
                "Ask the operator to add the licence to 'licences.opt_in' in the configuration "
                "file if its terms fit your use, or choose a preset that does not need this model."
            ),
            details={"model": entry.hub_id, "licence": entry.licence},
        )
    return entry


def registry_report(policy: LicencePolicy) -> list[dict[str, object]]:
    """Registry as plain data for ``get_server_info`` (flags opt-in licences)."""
    return [
        {
            "key": e.key,
            "hub_id": e.hub_id,
            "revision": e.revision,
            "licence": e.licence,
            "licence_source": e.licence_source,
            "size_mb": e.size_mb,
            "gpu": e.gpu,
            "used_by": e.used_by,
            "allowed": policy.is_allowed(e.licence),
            "opt_in": policy.is_opt_in(e.licence),
        }
        for e in REGISTRY
    ]
