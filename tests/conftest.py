from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from textloom.config import Settings
from textloom.core.services import Services

FIXTURES = Path(__file__).parent / "fixtures"
DOCS = FIXTURES / "docs"
ONTOLOGY = FIXTURES / "ontology"
SLICE = ONTOLOGY / "cigars-slice.ttl"
SLICE_SHAPES = ONTOLOGY / "cigars-slice-shapes.ttl"
FULL = ONTOLOGY / "cigars-2.1.0" / "ontology.ttl"
FULL_SHAPES = ONTOLOGY / "cigars-2.1.0" / "shapes.ttl"
CIGARS = "http://localhost:8000/ontology/cigars/"


def iri(name: str) -> str:
    return CIGARS + name.replace(" ", "%20")


@pytest.fixture
def gold() -> dict[str, Any]:
    return json.loads((FIXTURES / "gold.json").read_text(encoding="utf-8"))


#: A correct synonym pattern next to a known concept (FR-CAN-02); the fixture documents only
#: have "call a very dark wrapper a \"black cigar\"", which names a kind of wrapper (ADR 0030).
SYNONYM_DOC = "Maduro (or oscuro) is the darkest wrapper shade most shops sell.\n"


@pytest.fixture
def bucket(tmp_path: Path) -> Path:
    """An allowed bucket holding the TXT fixtures (no Docling needed)."""
    root = tmp_path / "bucket" / "docs"
    root.mkdir(parents=True)
    for f in sorted(DOCS.glob("*.txt")):
        shutil.copy(f, root / f.name)
    return root


MakeSettings = Callable[..., Settings]


@pytest.fixture
def make_settings(tmp_path: Path, bucket: Path) -> MakeSettings:
    def make(**config: Any) -> Settings:
        cfg: dict[str, Any] = {
            "buckets": [{"name": "fixtures", "uri": f"file://{bucket.resolve()}/"}],
            "ontology_sources": [
                {
                    "name": "cigars-slice",
                    "kind": "file",
                    "uri": f"file://{SLICE.resolve()}",
                    "shapes_uri": f"file://{SLICE_SHAPES.resolve()}",
                }
            ],
        }
        cfg.update(config)
        path = tmp_path / "textloom.yaml"
        path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
        return Settings(
            database_url=f"sqlite:///{tmp_path / 'state.db'}",
            config_file=path,
            cache_dir=tmp_path / "cache",
            export_dir=tmp_path / "exports",
        )

    return make


@pytest.fixture
def services(make_settings: MakeSettings) -> Services:
    return Services.from_settings(make_settings())
