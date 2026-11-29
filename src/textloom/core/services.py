"""Service container shared by the MCP server, the CLI and tests."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from textloom.config import Settings
from textloom.ontology.loaders import Loader, ResourceReader, loader_for, mcp_resource_reader
from textloom.stages.parse import ParseLimits
from textloom.state.db import Database
from textloom.storage.allowlist import Allowlist
from textloom.storage.buckets import Storage


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class Services:
    settings: Settings
    db: Database
    storage: Storage
    reader_factory: Callable[[Settings], ResourceReader] = field(default=mcp_resource_reader)
    # Opens an MCP client to Lakeloom for proposals; None = Streamable HTTP from settings.
    lakeloom_factory: Any = None

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        reader_factory: Callable[[Settings], ResourceReader] = mcp_resource_reader,
        migrate: bool = True,
    ) -> Services:
        db = Database(settings.database_url)
        if migrate:
            db.migrate()
        storage = Storage(Allowlist(settings.file_config.buckets))
        return cls(settings=settings, db=db, storage=storage, reader_factory=reader_factory)

    def loader(self, source: str) -> Loader:
        return loader_for(source, self.settings, self.storage, self.reader_factory)

    @property
    def parse_limits(self) -> ParseLimits:
        return ParseLimits(
            max_bytes=self.settings.max_doc_mb * 1024 * 1024, max_pages=self.settings.max_pages
        )
