"""Command line (FR-AGT-07): ``serve``, ``worker``, ``compile-profile``, ``parse``, ``db``.

``run``, ``export`` and ``bench`` arrive with jobs (M1).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from textloom import __version__
from textloom.config import Settings
from textloom.errors import TextloomError

app = typer.Typer(
    help="Textloom: ontology-guided extraction from documents, over MCP.", no_args_is_help=True
)


def _fail(exc: TextloomError) -> None:
    typer.echo(f"error: {exc.code}: {exc.message}\nhint: {exc.hint}", err=True)
    raise typer.Exit(code=2)


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def serve(
    transport: Annotated[str, typer.Option(help="stdio or http")] = "stdio",
    host: str = "127.0.0.1",
    port: int = 8080,
) -> None:
    """Run the MCP server (stdio, or Streamable HTTP at /mcp)."""
    from textloom.core.services import Services
    from textloom.server.app import build_server, http_app

    try:
        services = Services.from_settings(Settings())
        if transport == "stdio":
            build_server(services).run("stdio")
        elif transport == "http":
            import uvicorn

            uvicorn.run(http_app(services, host=host), host=host, port=port)
        else:
            raise typer.BadParameter("transport must be stdio or http")
    except TextloomError as exc:
        _fail(exc)


@app.command()
def worker() -> None:
    """Run an NLP worker (extraction jobs arrive in M1)."""
    typer.echo(
        "The worker has no jobs to run yet: extraction jobs arrive in milestone M1.", err=True
    )
    raise typer.Exit(code=0)


@app.command("compile-profile")
def compile_profile_cmd(
    ontology: Path,
    shapes: Annotated[Path | None, typer.Option(help="SHACL shapes (Turtle)")] = None,
    out: Annotated[Path | None, typer.Option(help="write the profile JSON here")] = None,
) -> None:
    """Compile an ontology file into an extraction profile; print hash and quality."""
    from textloom.ontology.compiler import compile_profile
    from textloom.ontology.loaders import FileLoader

    try:
        bundle = asyncio.run(
            FileLoader(
                ontology.name,
                str(ontology.resolve()),
                shapes_uri=str(shapes.resolve()) if shapes else None,
            ).load()
        )
        profile = compile_profile(bundle)
    except TextloomError as exc:
        _fail(exc)
        return
    if out:
        out.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(
        json.dumps(
            {"profile_hash": profile.profile_hash, "quality": profile.quality.summary()}, indent=2
        )
    )


@app.command()
def parse(path: Path) -> None:
    """Parse a local document and print its text units (page, section, offsets)."""
    from textloom.config import LicencePolicy, ParsingConfig
    from textloom.documents import media_type_for
    from textloom.stages.parse import ParseLimits, parse_bytes

    settings = Settings()
    data = path.read_bytes()
    try:
        doc = parse_bytes(
            data,
            uri=f"file://{path.resolve()}",
            sha256=hashlib.sha256(data).hexdigest(),
            media_type=media_type_for(path.name),
            parsing=ParsingConfig(),
            limits=ParseLimits(settings.max_doc_mb * 1024 * 1024, settings.max_pages),
            licences=LicencePolicy(),
        )
    except TextloomError as exc:
        _fail(exc)
        return
    json.dump(doc.model_dump(mode="json", exclude={"text"}), sys.stdout, indent=2)
    sys.stdout.write("\n")


@app.command("db-upgrade")
def db_upgrade() -> None:
    """Apply database migrations."""
    from textloom.state.db import Database

    Database(Settings().database_url).migrate()
    typer.echo("database is up to date")


if __name__ == "__main__":
    app()
