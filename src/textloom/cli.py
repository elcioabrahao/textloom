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


def _traces(service: str) -> None:
    """OpenTelemetry export when configured (NFR-OPS-01, ADR 0030)."""
    from textloom import __version__, tracing

    if tracing.configure(service, __version__):
        typer.echo(f"{service}: exporting OpenTelemetry traces over OTLP/HTTP", err=True)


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
        _traces("textloom-server")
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
def worker(
    once: Annotated[bool, typer.Option(help="process what is queued, then exit")] = False,
    poll: Annotated[float, typer.Option(help="seconds between polls when idle")] = 2.0,
    metrics_port: Annotated[
        int | None, typer.Option(help="serve Prometheus /metrics on this port (NFR-OPS-01)")
    ] = None,
) -> None:
    """Run an NLP worker: pipeline previews, document items of extraction jobs, then
    benchmark runs."""
    import time

    from textloom.core.jobs import run_worker, worker_id
    from textloom.core.services import Services

    try:
        services = Services.from_settings(Settings())
    except TextloomError as exc:
        _fail(exc)
        return
    owner = worker_id()
    _traces("textloom-worker")
    if metrics_port is not None:
        from textloom import metrics

        metrics.serve(metrics_port)
        typer.echo(f"metrics on :{metrics_port}/metrics", err=True)
    typer.echo(f"worker {owner} started", err=True)
    while True:
        done = run_worker(services, owner=owner)
        if done:
            typer.echo(f"processed {done} document(s)", err=True)
        if once:
            break
        time.sleep(poll)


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


models_app = typer.Typer(help="Model registry: list and pre-download models (NFR-DEP-02).")
app.add_typer(models_app, name="models")


@models_app.command("list")
def models_list() -> None:
    """Registered models, licences and whether the policy allows them."""
    from textloom.models_registry import registry_report

    policy = Settings().file_config.licences
    for m in registry_report(policy):
        flag = "allowed" if m["allowed"] else "blocked"
        typer.echo(f"{m['key']:<22} {m['hub_id']:<62} {m['licence']:<36} {flag}")


@models_app.command("download")
def models_download(
    keys: Annotated[
        list[str] | None, typer.Argument(help="registry keys (default: all allowed)")
    ] = None,
) -> None:
    """Download allowed Hub models at their pinned revisions into TEXTLOOM_MODEL_CACHE."""
    from huggingface_hub import (  # pyright: ignore[reportMissingTypeStubs]
        snapshot_download,  # pyright: ignore[reportUnknownVariableType]
    )

    from textloom.models_registry import HUB_FILES, all_entries, pin_main_ref, require_model

    settings = Settings()
    policy = settings.file_config.licences
    wanted = keys or [e.key for e in all_entries() if policy.is_allowed(e.licence)]
    for key in wanted:
        try:
            entry = require_model(key, policy)
        except TextloomError as exc:
            _fail(exc)
            return
        if not entry.hub_id.count("/") or entry.hub_id.startswith("spacy/"):
            typer.echo(f"skip {key}: installed as a Python package (uv sync --group models)")
            continue
        path = snapshot_download(
            entry.hub_id,
            revision=entry.revision,
            cache_dir=str(settings.model_cache),
            # Weights as safetensors only, plus configs, tokenizers and pooling configs.
            allow_patterns=list(HUB_FILES),
        )
        pin_main_ref(str(settings.model_cache), entry.hub_id, entry.revision)
        typer.echo(f"ok {key} -> {path}")


@app.command()
def bench(
    benchmark: Annotated[
        str, typer.Argument(help="text2kgbench, format-loss or redfm")
    ] = "text2kgbench",
    subset: Annotated[str, typer.Option(help="ci (203 sentences) or full")] = "ci",
    systems: Annotated[
        str | None,
        typer.Option(
            help="comma-separated systems (text2kgbench default: rules,hybrid,"
            "hybrid+adjudicator,llm-only; format-loss default: rules,hybrid)"
        ),
    ] = None,
    layouts: Annotated[
        str | None,
        typer.Option(help="format-loss only: comma-separated layouts (default: all)"),
    ] = None,
    languages: Annotated[
        str | None,
        typer.Option(help="redfm only: comma-separated languages (default: all ten)"),
    ] = None,
    labels: Annotated[
        str,
        typer.Option(help="redfm only: ontology label modes, comma-separated: en, native, all"),
    ] = "en,native",
    runs: Annotated[int, typer.Option(help="runs for non-deterministic (LLM) systems")] = 3,
    data: Annotated[Path, typer.Option(help="benchmark data root")] = Path("benchmarks/data"),
    out: Annotated[Path | None, typer.Option(help="write the Markdown report here")] = None,
    json_out: Annotated[Path | None, typer.Option("--json", help="write metrics as JSON")] = None,
    samples: Annotated[
        bool,
        typer.Option(help="quote benchmark sentences in error samples (not for committed reports)"),
    ] = False,
) -> None:
    """Run a benchmark through the normal pipeline (FR-EVAL-01..04, FR-EVAL-06).

    ``format-loss`` renders the Text2KGBench sentences to PDF and DOCX layouts, parses them and
    reports the F1 drop against plain text (FR-EVAL-04, ADR 0025). ``redfm`` measures
    extraction from natively written text in ten languages (ADR 0028)."""
    if benchmark not in ("text2kgbench", "format-loss", "redfm"):
        raise typer.BadParameter("use text2kgbench, format-loss or redfm")
    if benchmark == "redfm":
        _redfm(subset, systems, languages, labels, data, out, json_out)
        return
    import importlib.util

    from textloom.evaluation.harness import SYSTEMS, report_markdown, run_benchmark
    from textloom.models_registry import registry_report

    spec = importlib.util.spec_from_file_location(
        "fetch_text2kgbench",
        Path(__file__).resolve().parents[2] / "benchmarks" / "fetch_text2kgbench.py",
    )
    if spec is None or spec.loader is None:  # installed package without the script
        root = next((data / "text2kgbench").iterdir())
    else:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        root = module.fetch(data)
    default = (
        "rules,hybrid"
        if benchmark == "format-loss"
        else ("rules,hybrid,hybrid+adjudicator,llm-only")
    )
    chosen = [s.strip() for s in (systems or default).split(",") if s.strip()]
    unknown = sorted(set(chosen) - set(SYSTEMS))
    if unknown:
        raise typer.BadParameter(f"unknown systems {unknown}; use {list(SYSTEMS)}")
    settings = Settings()
    if benchmark == "format-loss":
        _format_loss(root, subset, chosen, layouts, settings, out, json_out)
        return

    def provider_factory(system: str) -> object:
        from textloom.llm import get_provider

        if system == "llm-only":
            return get_provider(settings.llm_provider)
        return get_provider(settings.adjudicator_provider or settings.llm_provider)

    try:
        result = run_benchmark(
            root,
            subset=subset,
            systems=chosen,
            runs=runs,
            model_cache=settings.model_cache,
            policy=settings.file_config.licences,
            provider_factory=provider_factory,
            progress=lambda m: typer.echo(m, err=True),
        )
    except TextloomError as exc:
        _fail(exc)
        return
    used: set[str] = {"spacy-en-sm"} | (
        {"gliner-multi", "gliner-relex-base", "minilm-multilingual", "mdeberta-v3-base"}
        if set(chosen) - {"rules", "llm-only"}
        else set()
    )
    models = [m for m in registry_report(settings.file_config.licences) if m["key"] in used]
    md = report_markdown(result, __version__, models, samples=samples)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(
            json.dumps(
                {
                    "subset": subset,
                    "dataset": result.dataset_commit,
                    "systems": result.table(),
                    "runs": result.runs,
                    "analysis": {k: a.as_dict() for k, a in result.analyses.items()},
                    "predictions": result.predictions,
                    "funnel": {
                        s: {k: dict(c) for k, c in f.items()} for s, f in result.funnels.items()
                    },
                },
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
    typer.echo(md)


def _redfm(
    subset: str,
    systems: str | None,
    languages: str | None,
    labels: str,
    data: Path,
    out: Path | None,
    json_out: Path | None,
) -> None:
    """Multilingual benchmark on RED^fm, SRED^fm and the Ukrainian silver set (ADR 0028)."""
    import importlib.util
    from typing import Any

    from textloom.evaluation import redfm
    from textloom.evaluation.harness import SYSTEMS
    from textloom.pipeline.runtime import ModelLoader

    scripts = Path(__file__).resolve().parents[2] / "benchmarks"
    modules: dict[str, Any] = {}
    for name in ("fetch_redfm", "build_uk_silver"):
        spec = importlib.util.spec_from_file_location(name, scripts / f"{name}.py")
        if spec is None or spec.loader is None:
            raise typer.BadParameter("run from a source checkout (benchmarks/ scripts needed)")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules[name] = module
    root = Path(modules["fetch_redfm"].fetch(data))
    langs = [x.strip() for x in (languages or ",".join(redfm.LANGUAGES)).split(",") if x.strip()]
    unknown_langs = sorted(set(langs) - set(redfm.LANGUAGES))
    if unknown_langs:
        raise typer.BadParameter(f"unknown languages {unknown_langs}; use {list(redfm.LANGUAGES)}")
    if "uk" in langs and not (root / "test.uk.jsonl").exists():
        modules["build_uk_silver"].fetch(root)
    modes = [x.strip() for x in labels.split(",") if x.strip()]
    if sorted(set(modes) - set(redfm.LABEL_MODES)):
        raise typer.BadParameter(f"labels must be among {list(redfm.LABEL_MODES)}")
    chosen = [s.strip() for s in (systems or "hybrid,llm-only").split(",") if s.strip()]
    unknown = sorted(set(chosen) - set(SYSTEMS))
    if unknown:
        raise typer.BadParameter(f"unknown systems {unknown}; use {list(SYSTEMS)}")
    settings = Settings()

    def provider_factory(system: str) -> object:
        from textloom.llm import get_provider

        return get_provider(settings.llm_provider)

    loader = ModelLoader(settings.file_config.licences, settings.model_cache)
    try:
        results = redfm.run_redfm(
            root,
            subset=subset,
            systems=chosen,
            languages=langs,
            label_modes=modes,
            loader=loader,
            provider_factory=provider_factory,
            progress=lambda m: typer.echo(m, err=True),
        )
    except TextloomError as exc:
        _fail(exc)
        return
    md = redfm.report_markdown(results, __version__, subset, f"RED^fm `{root.name}`")
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(
            json.dumps({"subset": subset, "rows": [r.row() for r in results]}, indent=2),
            encoding="utf-8",
        )
    typer.echo(md)


def _format_loss(
    root: Path,
    subset: str,
    systems: list[str],
    layouts: str | None,
    settings: Settings,
    out: Path | None,
    json_out: Path | None,
) -> None:
    import hashlib

    from textloom.config import ParsingConfig
    from textloom.evaluation import format_loss as fl
    from textloom.evaluation.harness import needs_llm, pipeline_runner, surface_object
    from textloom.evaluation.text2kgbench import iter_items
    from textloom.pipeline.runtime import ModelLoader
    from textloom.stages.parse import ParseLimits, parse_bytes

    if "llm-only" in systems or any(needs_llm(s) for s in systems):
        raise typer.BadParameter("format-loss runs pipeline systems without an LLM")
    chosen = [x.strip() for x in (layouts or ",".join(fl.LAYOUTS)).split(",") if x.strip()]
    unknown = sorted(set(chosen) - set(fl.LAYOUTS))
    if unknown:
        raise typer.BadParameter(f"unknown layouts {unknown}; use {list(fl.LAYOUTS)}")
    if "txt" not in chosen:
        chosen.insert(0, "txt")  # the reference
    policy = settings.file_config.licences
    parsing = ParsingConfig()
    limits = ParseLimits(max_bytes=50 * 1024 * 1024, max_pages=100)

    def parse(data: bytes, uri: str, media_type: str) -> object:
        return parse_bytes(
            data,
            uri=uri,
            sha256=hashlib.sha256(data).hexdigest(),
            media_type=media_type,
            parsing=parsing,
            limits=limits,
            licences=policy,
        )

    loader = ModelLoader(policy, settings.model_cache)
    items = list(iter_items(root, subset))
    try:
        results = fl.run_format_loss(
            items,
            systems,
            chosen,
            parse=parse,  # pyright: ignore[reportArgumentType]
            runners={s: pipeline_runner(s, loader) for s in systems},
            surface=surface_object,
            progress=lambda m: typer.echo(m, err=True),
        )
    except TextloomError as exc:
        _fail(exc)
        return
    commit = root.name if root.name != "data" else root.parent.name
    md = fl.report_markdown(results, __version__, subset, commit)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md, encoding="utf-8")
    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "subset": subset,
            "dataset": commit,
            "systems": {s: {k: r.summary() for k, r in by.items()} for s, by in results.items()},
        }
        json_out.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    typer.echo(md)


@app.command("db-upgrade")
def db_upgrade() -> None:
    """Apply database migrations."""
    from textloom.state.db import Database

    Database(Settings().database_url).migrate()
    typer.echo("database is up to date")


if __name__ == "__main__":
    app()
