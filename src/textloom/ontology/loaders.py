"""Ontology loaders: file, Git, Lakeloom (FR-ONT-01, FR-ONT-07).

Sources are configured by the operator (NFR-SEC-06) and referenced by name. An agent may also
pass a ``file://``/bucket URI, which must be inside the allowed buckets. Every loader returns
an :class:`OntologyBundle` with the raw bytes, so the compiler hashes exactly what was read.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

from textloom.config import LakeloomConfig, OntologySourceConfig, Settings
from textloom.errors import NotFoundError, UpstreamUnavailableError, ValidationError
from textloom.storage.buckets import Storage

_FORMATS = {
    ".ttl": "turtle",
    ".turtle": "turtle",
    ".nt": "nt",
    ".rdf": "xml",
    ".owl": "xml",
    ".xml": "xml",
    ".jsonld": "json-ld",
    ".json": "json-ld",
}


def rdf_format(name: str) -> str:
    fmt = _FORMATS.get(PurePosixPath(name).suffix.lower())
    if fmt is None:
        raise ValidationError(
            f"cannot tell the RDF format of {name}",
            hint="Use .ttl (Turtle), .rdf/.owl (RDF/XML), .nt or .jsonld files.",
        )
    return fmt


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class OntologyBundle:
    source_name: str
    kind: str
    locator: str
    release: str | None
    ontology_bytes: bytes
    ontology_format: str
    shapes_bytes: bytes | None = None
    context_bytes: bytes | None = None

    @property
    def ontology_sha256(self) -> str:
        return _sha(self.ontology_bytes)

    @property
    def shapes_sha256(self) -> str | None:
        return _sha(self.shapes_bytes) if self.shapes_bytes is not None else None


class Loader(Protocol):
    async def load(self) -> OntologyBundle: ...

    async def latest_release(self) -> str | None: ...


# ---------------------------------------------------------------- file


def _read_local(uri: str) -> bytes:
    path = uri.removeprefix("file://")
    try:
        return Path(path).read_bytes()
    except FileNotFoundError as exc:
        raise NotFoundError(
            f"ontology file {uri} does not exist",
            hint="The operator should check the ontology source in the configuration file.",
        ) from exc
    except OSError as exc:
        raise UpstreamUnavailableError(
            f"cannot read ontology file {uri}: {type(exc).__name__}",
            hint="The operator should check file permissions.",
        ) from exc


class FileLoader:
    """A file named in the configuration (trusted) or a URI inside the allowed buckets."""

    def __init__(
        self,
        name: str,
        uri: str,
        *,
        shapes_uri: str | None = None,
        context_uri: str | None = None,
        storage: Storage | None = None,
    ) -> None:
        self.name, self.uri, self.shapes_uri, self.context_uri = name, uri, shapes_uri, context_uri
        self._storage = storage  # set => agent-supplied URI, read through the allowlist

    def _read(self, uri: str) -> bytes:
        if self._storage is not None:
            return self._storage.read_bytes(uri)
        if uri.startswith("file://") or "://" not in uri:
            return _read_local(uri)
        raise ValidationError(
            f"configured ontology file {uri} must be a file:// URI",
            hint="Use kind=git or kind=lakeloom for remote sources, or a bucket URI as source.",
        )

    async def load(self) -> OntologyBundle:
        data = await asyncio.to_thread(self._read, self.uri)
        shapes = await asyncio.to_thread(self._read, self.shapes_uri) if self.shapes_uri else None
        context = (
            await asyncio.to_thread(self._read, self.context_uri) if self.context_uri else None
        )
        return OntologyBundle(
            source_name=self.name,
            kind="file",
            locator=self.uri,
            release=None,
            ontology_bytes=data,
            ontology_format=rdf_format(self.uri),
            shapes_bytes=shapes,
            context_bytes=context,
        )

    async def latest_release(self) -> str | None:
        return None


# ---------------------------------------------------------------- git

_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _git(args: list[str], cwd: Path | None = None, timeout: float = 120) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    git = shutil.which("git")
    if git is None:
        raise UpstreamUnavailableError(
            "git is not installed", hint="The operator should install git on the server."
        )
    try:
        proc = subprocess.run(  # noqa: S603 - fixed git argv, repo URL from operator config
            [git, *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpstreamUnavailableError(
            f"git {args[0]} failed: {type(exc).__name__}",
            hint="The operator should check that git is installed and the remote is reachable.",
        ) from exc
    if proc.returncode != 0:
        raise UpstreamUnavailableError(
            f"git {args[0]} failed: {proc.stderr.strip()[:300]}",
            hint="The operator should check the repository URL, tag and access rights.",
        )
    return proc.stdout


def semver_key(tag: str) -> tuple[int, int, int, str]:
    m = _SEMVER.search(tag)
    return (int(m[1]), int(m[2]), int(m[3]), tag) if m else (-1, -1, -1, tag)


class GitLoader:
    """A Git repository and tag configured by the operator (e.g. ``<slug>/v<semver>``)."""

    def __init__(self, cfg: OntologySourceConfig, cache_dir: Path) -> None:
        assert cfg.repo
        assert cfg.tag
        self.cfg = cfg
        key = hashlib.sha256(cfg.repo.encode()).hexdigest()[:16]
        self.dir = cache_dir / "git" / key / re.sub(r"[^A-Za-z0-9._-]", "_", cfg.tag)

    def _checkout(self) -> str:
        assert self.cfg.repo
        assert self.cfg.tag
        if not (self.dir / ".git").exists():
            self.dir.parent.mkdir(parents=True, exist_ok=True)
            _git(
                [
                    "clone",
                    "--quiet",
                    "--depth",
                    "1",
                    "--branch",
                    self.cfg.tag,
                    "--",
                    self.cfg.repo,
                    str(self.dir),
                ]
            )
        return _git(["rev-parse", "HEAD"], cwd=self.dir).strip()

    def _file(self, rel: str | None) -> bytes | None:
        if rel is None:
            return None
        path = (self.dir / rel).resolve()
        if not path.is_relative_to(self.dir.resolve()):
            raise ValidationError(f"path {rel} escapes the repository", hint="Fix the config.")
        return path.read_bytes() if path.exists() else None

    async def load(self) -> OntologyBundle:
        commit = await asyncio.to_thread(self._checkout)
        data = self._file(self.cfg.path)
        if data is None:
            raise NotFoundError(
                f"{self.cfg.path} not found at tag {self.cfg.tag}",
                hint="The operator should check 'path' for this ontology source.",
            )
        return OntologyBundle(
            source_name=self.cfg.name,
            kind="git",
            locator=f"{self.cfg.repo}@{self.cfg.tag}#{commit}",
            release=self.cfg.tag,
            ontology_bytes=data,
            ontology_format=rdf_format(self.cfg.path),
            shapes_bytes=self._file(self.cfg.shapes_path),
            context_bytes=self._file(self.cfg.context_path),
        )

    async def latest_release(self) -> str | None:
        assert self.cfg.repo
        out = await asyncio.to_thread(_git, ["ls-remote", "--tags", "--", self.cfg.repo])
        pattern = re.compile(self.cfg.tag_pattern) if self.cfg.tag_pattern else None
        tags = sorted(
            {
                line.split("refs/tags/", 1)[1].removesuffix("^{}")
                for line in out.splitlines()
                if "refs/tags/" in line
            }
        )
        if pattern is not None:
            tags = [t for t in tags if pattern.fullmatch(t)]
        return max(tags, key=semver_key) if tags else None


# ---------------------------------------------------------------- lakeloom

ResourceReader = Callable[[str], Awaitable[bytes | None]]


class LakeloomLoader:
    """Reads ``lakeloom://models/{slug}/...`` MCP resources (ADR 0002). Resource names come
    from configuration. ``reader`` is injected (an MCP client session in production, a fake
    in tests)."""

    def __init__(self, name: str, slug: str, cfg: LakeloomConfig, reader: ResourceReader) -> None:
        self.name, self.slug, self.cfg, self._reader = name, slug, cfg, reader

    async def _read(self, key: str) -> bytes | None:
        template = self.cfg.resource_templates.get(key)
        if template is None:
            return None
        return await self._reader(template.format(slug=self.slug))

    async def load(self) -> OntologyBundle:
        data = await self._read("ontology")
        if data is None:
            raise NotFoundError(
                f"Lakeloom has no ontology for model {self.slug!r}",
                hint="Check the model slug, or publish a release of the model in Lakeloom.",
            )
        return OntologyBundle(
            source_name=self.name,
            kind="lakeloom",
            locator=self.cfg.resource_templates["ontology"].format(slug=self.slug),
            release=None,
            ontology_bytes=data,
            ontology_format="turtle",
            shapes_bytes=await self._read("shapes"),
            context_bytes=await self._read("context"),
        )

    async def latest_release(self) -> str | None:
        return None


def mcp_resource_reader(settings: Settings) -> ResourceReader:
    """Read Lakeloom MCP resources over Streamable HTTP as the agent principal."""
    cfg = settings.file_config.lakeloom
    url = cfg.mcp_url or settings.lakeloom_url
    if not url:
        raise UpstreamUnavailableError(
            "no Lakeloom endpoint is configured",
            hint="The operator should set lakeloom.mcp_url (or TEXTLOOM_LAKELOOM_URL).",
        )

    async def read(uri: str) -> bytes | None:
        from textloom.outputs.lakeloom_client import read_resource

        return await read_resource(settings, url, uri)

    return read


def loader_for(
    source: str,
    settings: Settings,
    storage: Storage,
    reader_factory: Callable[[Settings], ResourceReader] = mcp_resource_reader,
) -> Loader:
    """Build the loader for a configured source name, or an allowed bucket URI."""
    if "://" in source:
        storage.allowlist.check(source)
        return FileLoader(source, source, storage=storage)
    cfg = settings.file_config.ontology_source(source)
    if cfg is None:
        names = [s.name for s in settings.file_config.ontology_sources]
        raise NotFoundError(
            f"no ontology source named {source!r}",
            hint=f"Use one of the configured sources {names}, or a file URI inside an "
            "allowed bucket.",
            details={"configured": names},
        )
    if cfg.kind == "file":
        assert cfg.uri
        return FileLoader(cfg.name, cfg.uri, shapes_uri=cfg.shapes_uri, context_uri=cfg.context_uri)
    if cfg.kind == "git":
        return GitLoader(cfg, settings.cache_dir)
    assert cfg.model
    return LakeloomLoader(
        cfg.name, cfg.model, settings.file_config.lakeloom, reader_factory(settings)
    )


def describe_source(source: str, settings: Settings) -> dict[str, Any]:
    cfg = settings.file_config.ontology_source(source)
    if cfg is None:
        return {"name": source, "kind": "file"}
    return {"name": cfg.name, "kind": cfg.kind, "release": cfg.tag, "model": cfg.model}
