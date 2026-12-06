"""Settings (environment) and operator configuration file (REQUIREMENTS §10, NFR-SEC-06, -08).

Environment variables (``TEXTLOOM_*``) hold deployment settings and secrets; the YAML file at
``TEXTLOOM_CONFIG_FILE`` holds what operators configure: allowed buckets, ontology sources,
the Lakeloom endpoint, licence policy and guide thresholds. Agents never pass URLs of
endpoints or credentials; they reference configured items by name.
"""

from __future__ import annotations

import os
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from textloom.errors import ValidationError

PERMISSIVE_LICENCES: tuple[str, ...] = (
    "Apache-2.0",
    "MIT",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC-BY-4.0",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BucketConfig(_Strict):
    """An allowed bucket or prefix (FR-DOC-02). ``storage_options`` maps an fsspec option to
    the *name* of an environment variable that holds its value (FR-DOC-01)."""

    name: str
    uri: str
    storage_options: dict[str, str] = Field(default_factory=dict)
    storage_options_static: dict[str, Any] = Field(default_factory=dict)


class OntologySourceConfig(_Strict):
    """An ontology source configured by the operator (FR-ONT-01)."""

    name: str
    kind: Literal["file", "git", "lakeloom"]
    # file
    uri: str | None = None
    shapes_uri: str | None = None
    context_uri: str | None = None
    # git
    repo: str | None = None
    tag: str | None = None
    path: str = "ontology.ttl"
    shapes_path: str | None = "shapes.ttl"
    context_path: str | None = None
    tag_pattern: str | None = None
    # lakeloom
    model: str | None = None

    @model_validator(mode="after")
    def _check_kind_fields(self) -> OntologySourceConfig:
        if self.kind == "file" and not self.uri:
            raise ValueError(f"ontology source {self.name!r}: kind=file needs 'uri'")
        if self.kind == "git" and not (self.repo and self.tag):
            raise ValueError(f"ontology source {self.name!r}: kind=git needs 'repo' and 'tag'")
        if self.kind == "lakeloom" and not self.model:
            raise ValueError(f"ontology source {self.name!r}: kind=lakeloom needs 'model'")
        return self


class LakeloomConfig(_Strict):
    """Lakeloom endpoint. Tool names are mapped here, never hard-coded (CLAUDE.md)."""

    mcp_url: str | None = None
    http_url: str | None = None
    default_model: str | None = None  # model slug that receives proposals
    token_url: str | None = None
    tools: dict[str, str] = Field(
        default_factory=lambda: {
            "propose_add_concepts": "propose_add_concepts",
            "propose_add_hierarchy": "propose_add_hierarchy",
            "propose_add_relation": "propose_add_relation",
            "propose_change": "propose_change",
            "get_proposal": "get_proposal",
            "submit_proposal": "submit_proposal",
            "get_next_steps": "get_next_steps",
        }
    )
    resource_templates: dict[str, str] = Field(
        default_factory=lambda: {
            "ontology": "lakeloom://models/{slug}/ontology.ttl",
            "shapes": "lakeloom://models/{slug}/shapes.ttl",
            "context": "lakeloom://models/{slug}/context.jsonld",
        }
    )


class ExportConfig(_Strict):
    """An allowed export destination (NFR-SEC-06): agents name it, never pass a URL."""

    name: str
    uri: str
    storage_options: dict[str, str] = Field(default_factory=dict[str, str])


class LicencePolicy(_Strict):
    """FR-LIC-02: only permissive licences load unless the operator opts in."""

    allow: tuple[str, ...] = PERMISSIVE_LICENCES
    opt_in: tuple[str, ...] = ()

    def is_allowed(self, licence: str) -> bool:
        parts = [p.strip() for p in licence.replace("(", "").replace(")", "").split(" AND ")]
        allowed = set(self.allow) | set(self.opt_in)
        return all(p in allowed for p in parts)

    def is_opt_in(self, licence: str) -> bool:
        parts = [p.strip() for p in licence.split(" AND ")]
        return any(p in self.opt_in and p not in self.allow for p in parts)


class GuideThresholds(_Strict):
    """Thresholds for the guide's signals (FR-GDE-09). Defaults documented next to each
    detector in ``core/next_steps.py``."""

    g3_failed_document_share: float = 0.1
    g9_refresh_hours: float = 24.0
    g11_min_issues: int = 1
    g11_ambiguous_min: int = 1
    g12_documents_without_facts_share: float = 0.5
    g13_rejection_share: float = 0.3
    g13_min_rejected: int = 3
    g14_regression_f1: float = 0.02
    g15_min_language_share: float = 0.05
    g15_min_label_coverage: float = 0.5


class ParsingConfig(_Strict):
    pdf_pipeline: Literal["native", "standard"] = "native"
    timeout_seconds: float = 120.0
    memory_limit_mb: int = 2048
    needs_ocr_min_chars_per_page: int = 20


class FileConfig(_Strict):
    """The operator configuration file (``TEXTLOOM_CONFIG_FILE``)."""

    buckets: tuple[BucketConfig, ...] = ()
    exports: tuple[ExportConfig, ...] = ()
    default_preset: str = "balanced"
    ontology_sources: tuple[OntologySourceConfig, ...] = ()
    lakeloom: LakeloomConfig = Field(default_factory=LakeloomConfig)
    licences: LicencePolicy = Field(default_factory=LicencePolicy)
    guide: GuideThresholds = Field(default_factory=GuideThresholds)
    parsing: ParsingConfig = Field(default_factory=ParsingConfig)
    scope_groups: dict[str, tuple[str, ...]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _unique_names(self) -> FileConfig:
        for label, items in (("bucket", self.buckets), ("ontology source", self.ontology_sources)):
            names = [i.name for i in items]
            dupes = sorted({n for n in names if names.count(n) > 1})
            if dupes:
                raise ValueError(f"duplicate {label} names: {dupes}")
        return self

    def ontology_source(self, name: str) -> OntologySourceConfig | None:
        return next((s for s in self.ontology_sources if s.name == name), None)


class Settings(BaseSettings):
    """Environment settings (REQUIREMENTS §10)."""

    model_config = SettingsConfigDict(env_prefix="TEXTLOOM_", extra="ignore")

    env: Literal["development", "production"] = "development"
    database_url: str = "sqlite:////data/textloom.db"
    config_file: Path = Path("/config/textloom.yaml")
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    # JWKS URL when the issuer's public URL is not reachable from the server (containers).
    oidc_jwks_url: str | None = None
    resource_url: str | None = None
    lakeloom_url: str | None = None
    lakeloom_client_id: str | None = None
    lakeloom_client_secret: SecretStr | None = None
    lakeloom_client_secret_file: Path | None = None
    store_text: bool = False
    model_cache: Path = Path("/models")
    cache_dir: Path = Path("/data/cache")
    # Folder of the built-in ``local`` export destination (ADR 0029), used when the
    # configuration file declares no destination named ``local``.
    export_dir: Path = Path("/data/exports")
    # Torch device for GLiNER and the embedding model (NFR-DEP-01): "cpu", "cuda" or "auto"
    # (CUDA when available). The GPU worker image sets "auto".
    device: Literal["cpu", "cuda", "auto"] = "cpu"
    max_doc_mb: int = 100
    max_pages: int = 2000
    adjudicator_provider: str | None = None  # jev | openrouter
    llm_provider: str = "openrouter"  # generative provider for the llm-only baseline
    guide_max_steps: int = 5
    benchmark_data: Path = Path("benchmarks/data")

    @field_validator(
        "config_file",
        "model_cache",
        "cache_dir",
        "export_dir",
        "benchmark_data",
        "lakeloom_client_secret_file",
        mode="after",
    )
    @classmethod
    def _expand_home(cls, value: Path | None) -> Path | None:
        """``~`` is expanded even when no shell did it (CI ``env:`` values, .env files)."""
        return value.expanduser() if value is not None else None

    @cached_property
    def file_config(self) -> FileConfig:
        return load_file_config(self.config_file)

    @property
    def lakeloom_configured(self) -> bool:
        """A Lakeloom endpoint is set: proposals can be sent there (ADR 0029)."""
        return bool(self.file_config.lakeloom.mcp_url or self.lakeloom_url)

    def export_destinations(self) -> tuple[ExportConfig, ...]:
        """Configured destinations, plus the built-in ``local`` folder unless one is named
        ``local`` (ADR 0029): results can always be written in standard formats."""
        dests = self.file_config.exports
        if any(d.name == "local" for d in dests):
            return dests
        local = ExportConfig(name="local", uri=self.export_dir.expanduser().resolve().as_uri())
        return (*dests, local)

    def lakeloom_secret(self) -> str | None:
        """Secret from env or ``*_FILE`` (NFR-SEC-08). Never logged or returned by tools."""
        if self.lakeloom_client_secret is not None:
            return self.lakeloom_client_secret.get_secret_value()
        if self.lakeloom_client_secret_file is not None:
            return self.lakeloom_client_secret_file.read_text(encoding="utf-8").strip()
        return None


def load_file_config(path: Path) -> FileConfig:
    if not path.exists():
        return FileConfig()
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValidationError(
            f"configuration file {path} is not a mapping",
            hint="Fix the YAML file; the README section 'Configuration file' describes the format.",
        )
    raw = _expand_env(raw)
    try:
        return FileConfig.model_validate(raw)
    except ValueError as exc:
        raise ValidationError(
            f"invalid configuration file {path}: {exc}",
            hint="Fix the YAML file; the README section 'Configuration file' describes the format.",
        ) from exc


def _expand_env(value: Any) -> Any:
    """Expand ``${VAR}`` in configuration strings (paths, URLs; not secrets)."""
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_expand_env(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value
