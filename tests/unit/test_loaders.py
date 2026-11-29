"""FR-ONT-01, FR-ONT-07: file, Git and Lakeloom loaders."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from tests.conftest import SLICE, SLICE_SHAPES
from textloom.config import LakeloomConfig, OntologySourceConfig
from textloom.errors import NotFoundError, UpstreamUnavailableError
from textloom.ontology.compiler import compile_profile
from textloom.ontology.loaders import FileLoader, GitLoader, LakeloomLoader
from textloom.outputs.lakeloom_client import contents_to_bytes


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
        },
    )


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "onto-repo"
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    shutil.copy(SLICE, repo / "ontology.ttl")
    shutil.copy(SLICE_SHAPES, repo / "shapes.ttl")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "r1", cwd=repo)
    _git("tag", "cigars/v2.1.0", cwd=repo)
    (repo / "README").write_text("x")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "r2", cwd=repo)
    _git("tag", "cigars/v2.10.0", cwd=repo)
    _git("tag", "other/v9.0.0", cwd=repo)
    return repo


def test_fr_ont_01_git_loader_reads_tag_and_records_commit(git_repo: Path, tmp_path: Path) -> None:
    cfg = OntologySourceConfig(
        name="g", kind="git", repo=str(git_repo), tag="cigars/v2.1.0", tag_pattern=r"cigars/v.*"
    )
    loader = GitLoader(cfg, tmp_path / "cache")
    bundle = asyncio.run(loader.load())
    assert bundle.release == "cigars/v2.1.0"
    assert "#" in bundle.locator
    assert bundle.shapes_bytes is not None
    assert compile_profile(bundle).body.concepts
    # FR-ONT-07: newest release by semantic version, filtered by the pattern
    assert asyncio.run(loader.latest_release()) == "cigars/v2.10.0"


def test_fr_ont_01_git_loader_unknown_tag(git_repo: Path, tmp_path: Path) -> None:
    cfg = OntologySourceConfig(name="g", kind="git", repo=str(git_repo), tag="nope")
    with pytest.raises(UpstreamUnavailableError):
        asyncio.run(GitLoader(cfg, tmp_path / "c").load())


def test_fr_ont_01_file_loader_missing_file(tmp_path: Path) -> None:
    with pytest.raises(NotFoundError):
        asyncio.run(FileLoader("f", f"file://{tmp_path}/none.ttl").load())


def _fake_lakeloom() -> MCPServer[Any]:
    server: MCPServer[Any] = MCPServer("fake-lakeloom")

    @server.resource("lakeloom://models/{slug}/ontology.ttl", mime_type="text/turtle")
    def ontology(slug: str) -> str:
        if slug != "cigars":
            raise ValueError("unknown model")
        return SLICE.read_text(encoding="utf-8")

    @server.resource("lakeloom://models/{slug}/shapes.ttl", mime_type="text/turtle")
    def shapes(slug: str) -> str:
        return SLICE_SHAPES.read_text(encoding="utf-8")

    _ = (ontology, shapes)
    return server


async def _read_via_mcp(server: MCPServer[Any], uri: str) -> bytes | None:
    async with Client(server) as client:
        try:
            result = await client.read_resource(uri)
        except Exception:
            return None
        return contents_to_bytes(list(result.contents))


def test_fr_ont_01_lakeloom_loader_reads_mcp_resources() -> None:
    server = _fake_lakeloom()

    async def reader(uri: str) -> bytes | None:
        return await _read_via_mcp(server, uri)

    loader = LakeloomLoader("ll", "cigars", LakeloomConfig(), reader)
    bundle = asyncio.run(loader.load())
    assert bundle.kind == "lakeloom"
    assert bundle.locator == "lakeloom://models/cigars/ontology.ttl"
    assert bundle.shapes_bytes
    assert bundle.context_bytes is None
    assert compile_profile(bundle).profile_hash


def test_fr_ont_01_lakeloom_unknown_model() -> None:
    server = _fake_lakeloom()

    async def reader(uri: str) -> bytes | None:
        return await _read_via_mcp(server, uri)

    with pytest.raises(NotFoundError):
        asyncio.run(LakeloomLoader("ll", "wine", LakeloomConfig(), reader).load())
