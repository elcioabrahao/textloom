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

#: Files fetched from the Hub for a pinned revision (``textloom models download`` and the
#: worker's loader): safetensors weights, configs, tokenizers, sentence-transformers pooling.
#: Pickled ``.bin`` weights are never downloaded nor loaded.
HUB_FILES = ("*.json", "*.safetensors", "*.model", "*.txt", "*.md", "1_Pooling/*")


def pin_main_ref(cache_dir: str, hub_id: str, revision: str) -> bool:
    """Make ``main`` resolve to the pinned revision in a Hugging Face cache, if unset.

    GLiNER builds its backbone and tokenizer from the name in its config
    (``microsoft/mdeberta-v3-base``) at ``main``. Offline, the Hub cache resolves ``main``
    only through ``refs/main``, which a download at a pinned revision does not write, so a
    fresh cache (CI, images) failed. Pointing ``main`` at the registry's revision keeps every
    load on the pinned files. An existing ref is left alone. Returns whether it was written.
    """
    from pathlib import Path

    ref = Path(cache_dir) / f"models--{hub_id.replace('/', '--')}" / "refs" / "main"
    if ref.exists():
        return False
    ref.parent.mkdir(parents=True, exist_ok=True)
    ref.write_text(revision, encoding="utf-8")
    return True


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
    #: Registry keys this model loads by Hub name at ``main`` (GLiNER's backbone tokenizer
    #: and config); their ``main`` is pinned to the registry revision (``pin_main_ref``).
    requires: tuple[str, ...] = ()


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
    ModelEntry(
        key="gliner-multi",
        hub_id="urchade/gliner_multi-v2.1",
        revision="443d26d654e0324125a96bebd8e796c14ff2efe6",
        licence="Apache-2.0",
        licence_source="https://huggingface.co/urchade/gliner_multi-v2.1 (card metadata)",
        verified_on="2026-11-29",
        size_mb=1160,
        gpu="optional",
        used_by="mentions_gliner (zero-shot mentions, multilingual)",
        requires=("mdeberta-v3-base",),
    ),
    ModelEntry(
        key="mdeberta-v3-base",
        hub_id="microsoft/mdeberta-v3-base",
        revision="a0484667b22365f84929a935b5e50a51f71f159d",
        licence="MIT",
        licence_source="https://huggingface.co/microsoft/mdeberta-v3-base (card metadata)",
        verified_on="2026-11-29",
        size_mb=1,
        gpu="no",
        used_by="gliner-multi (tokenizer and backbone config, fetched transitively)",
    ),
    ModelEntry(
        key="gliner-relex-base",
        hub_id="knowledgator/gliner-relex-base-v1.0",
        revision="e6a880049a19c5cc222a7a479c32e84b0d8cdd9a",
        licence="Apache-2.0",
        licence_source="https://huggingface.co/knowledgator/gliner-relex-base-v1.0 (card metadata)",
        verified_on="2026-11-29",
        size_mb=900,
        gpu="optional",
        used_by="relations (zero-shot relation extraction, default)",
    ),
    ModelEntry(
        key="gliner-relex-large",
        hub_id="knowledgator/gliner-relex-large-v1.0",
        revision="4aedc9226a5ac9e2f6b5ea3e91c1ee577c88a290",
        licence="Apache-2.0",
        licence_source=(
            "https://huggingface.co/knowledgator/gliner-relex-large-v1.0 (card metadata)"
        ),
        verified_on="2026-11-29",
        size_mb=1870,
        gpu="optional",
        used_by="relations (optional larger model)",
    ),
    ModelEntry(
        key="minilm-multilingual",
        hub_id="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        revision="e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
        licence="Apache-2.0",
        licence_source=(
            "https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
            " (card metadata)"
        ),
        verified_on="2026-11-29",
        size_mb=470,
        gpu="no",
        used_by="linking (embedding similarity of labels and definitions)",
    ),
    ModelEntry(
        key="spacy-en-sm",
        hub_id="spacy/en_core_web_sm",
        revision="3.8.0",
        licence="MIT",
        licence_source="https://huggingface.co/spacy/en_core_web_sm (card metadata)",
        verified_on="2026-11-29",
        size_mb=13,
        gpu="no",
        used_by="linguistic (English)",
    ),
)


def all_entries() -> tuple[ModelEntry, ...]:
    """Core entries plus the models that installed language packs bring (FR-EXT-11)."""
    from textloom.languages import installed_packs

    extra = tuple(m for p in installed_packs().values() for m in p.models)
    core = {e.key for e in REGISTRY}
    return REGISTRY + tuple(m for m in extra if m.key not in core)


def get_model(key: str) -> ModelEntry:
    for entry in all_entries():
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
        for e in all_entries()
    ]
