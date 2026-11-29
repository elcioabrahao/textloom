"""Pipeline presets shipped with the server (FR-WS-02) and the stage registry (FR-EXT-01).

Stages other than ``parse`` arrive in M1; presets already name them so workspaces created now
keep their configuration. A preset's configuration hash feeds guide signal G10.
"""

from __future__ import annotations

import hashlib
import json
from importlib.metadata import entry_points
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from textloom.errors import ValidationError


class PipelineConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    preset: str
    stages: list[str]
    thresholds: dict[str, float] = Field(default_factory=dict[str, float])
    options: dict[str, Any] = Field(default_factory=dict[str, Any])
    requires: list[str] = Field(default_factory=list[str])
    description: str

    def config_hash(self, overrides: dict[str, Any] | None = None) -> str:
        data = {"preset": self.model_dump(mode="json"), "overrides": overrides or {}}
        return hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


_BASE = ["parse", "linguistic", "mentions_lexical"]
PRESETS: dict[str, PipelineConfig] = {
    p.preset: p
    for p in (
        PipelineConfig(
            preset="precise",
            stages=[*_BASE, "linking", "values", "validation", "candidates"],
            thresholds={"mention": 0.9, "link": 0.9, "review_below": 0.5},
            description="Exact matches of ontology labels, then validation: few, safe results.",
        ),
        PipelineConfig(
            preset="balanced",
            stages=[
                *_BASE,
                "mentions_gliner",
                "linking",
                "values",
                "relations",
                "validation",
                "candidates",
            ],
            thresholds={"mention": 0.5, "link": 0.75, "relation": 0.6, "review_below": 0.7},
            options={"relation_extractors": ["rules", "relex"], "linking_embeddings": True},
            description="Labels plus a zero-shot model for mentions and relations (default).",
        ),
        PipelineConfig(
            preset="recall",
            stages=[
                *_BASE,
                "mentions_gliner",
                "linking",
                "values",
                "relations",
                "validation",
                "candidates",
            ],
            thresholds={"mention": 0.3, "link": 0.6, "relation": 0.4, "review_below": 0.6},
            options={"relation_extractors": ["rules", "relex"], "linking_embeddings": True},
            description="Lower thresholds: more results and more candidates to review.",
        ),
        PipelineConfig(
            preset="balanced+adjudicator",
            stages=[
                *_BASE,
                "mentions_gliner",
                "linking",
                "values",
                "relations",
                "adjudicator",
                "validation",
                "candidates",
            ],
            thresholds={
                "mention": 0.5,
                "link": 0.75,
                "relation": 0.6,
                "review_below": 0.7,
                "adjudicate_below": 0.7,
            },
            options={"relation_extractors": ["rules", "relex"], "linking_embeddings": True},
            requires=["adjudicator_provider"],
            description="Balanced, with an optional LLM choosing among extractor options for "
            "low-confidence cases (needs a provider configured by the operator).",
        ),
    )
}
DEFAULT_PRESET = "balanced"


def get_preset(name: str, *, adjudicator_configured: bool = False) -> PipelineConfig:
    preset = PRESETS.get(name)
    if preset is None:
        raise ValidationError(
            f"unknown pipeline preset {name!r}",
            hint=f"Use one of {sorted(PRESETS)}; 'balanced' is the default.",
        )
    if "adjudicator_provider" in preset.requires and not adjudicator_configured:
        raise ValidationError(
            f"preset {name!r} needs an LLM provider, and none is configured",
            hint="Use 'balanced', or ask the operator to set TEXTLOOM_ADJUDICATOR_PROVIDER.",
        )
    return preset


def registered_stages() -> list[dict[str, Any]]:
    """Stages registered through the ``textloom.stages`` entry point."""
    out: list[dict[str, Any]] = []
    for ep in sorted(entry_points(group="textloom.stages"), key=lambda e: e.name):
        try:
            cls = ep.load()
        except Exception as exc:  # a broken plugin must not break get_server_info
            out.append({"name": ep.name, "error": f"{type(exc).__name__}: {exc}"})
            continue
        out.append(
            {
                "name": getattr(cls, "name", ep.name),
                "inputs": list(getattr(cls, "inputs", ())),
                "outputs": list(getattr(cls, "outputs", ())),
                "models": list(getattr(cls, "models", ())),
                "optional_models": list(getattr(cls, "optional_models", ())),
                "needs_gpu": bool(getattr(cls, "needs_gpu", False)),
            }
        )
    return out
