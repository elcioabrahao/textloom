"""Load an ontology source and store its compiled profile (FR-ONT-01..05, FR-ONT-07)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from textloom.core.services import Services
from textloom.errors import NotFoundError, TextloomError
from textloom.ontology.compiler import COMPILER_VERSION, compile_profile
from textloom.ontology.profile import Overrides, Profile
from textloom.state.db import audit
from textloom.state.models import Profile as ProfileRow


@dataclass
class LoadResult:
    row_id: int
    ok: bool
    profile: Profile | None
    error: TextloomError | None


async def load_and_compile(
    services: Services, source: str, overrides: Overrides | None, principal: str
) -> LoadResult:
    """Load ``source`` and compile it. A failure is stored too (guide signal G1)."""
    profile: Profile | None = None
    error: TextloomError | None = None
    shapes_ttl: str | None = None
    context_json: str | None = None
    # A bad reference (unknown name, URI outside the buckets) is the caller's error: raise it.
    # Failures while reading or compiling are recorded, so the guide can report them (G1).
    loader = services.loader(source)
    latest: str | None = None
    try:
        bundle = await loader.load()
        profile = compile_profile(bundle, overrides)
        if bundle.shapes_bytes is not None:
            shapes_ttl = bundle.shapes_bytes.decode("utf-8", errors="replace")
        if bundle.context_bytes is not None:
            context_json = bundle.context_bytes.decode("utf-8", errors="replace")
        try:
            latest = await loader.latest_release()
        except TextloomError:
            latest = None  # a release check must never block loading
    except TextloomError as exc:
        error = exc
    with services.db.session() as s:
        row = ProfileRow(
            source_name=source,
            compiler_version=COMPILER_VERSION,
            status="ok" if profile else "failed",
        )
        if profile is not None:
            row.profile_hash = profile.profile_hash
            row.ontology_hash = profile.source.ontology_sha256
            row.release = profile.source.release
            row.profile_json = profile.model_dump_json()
            row.quality_json = profile.quality.summary()
            row.shapes_ttl = shapes_ttl
            row.context_json = context_json
            row.latest_release = latest
        else:
            assert error is not None
            row.error = error.message
            row.error_code = error.code
        s.add(row)
        s.flush()
        audit(
            s,
            principal,
            "load_ontology",
            source,
            status=row.status,
            profile_hash=row.profile_hash,
            error=row.error_code,
        )
        return LoadResult(row_id=row.id, ok=profile is not None, profile=profile, error=error)


def get_profile_row(session: Session, row_id: int) -> ProfileRow:
    row = session.get(ProfileRow, row_id)
    if row is None:
        raise NotFoundError(f"no profile {row_id}", hint="Run load_ontology.")
    return row


def latest_profile_rows(session: Session) -> list[ProfileRow]:
    """Most recent profile row per source name (for the setup guide)."""
    rows = list(session.scalars(select(ProfileRow).order_by(ProfileRow.id.desc())))
    latest: dict[str, ProfileRow] = {}
    for row in rows:
        latest.setdefault(row.source_name, row)
    return [latest[k] for k in sorted(latest)]


def profile_from_row(row: ProfileRow) -> Profile | None:
    return Profile.model_validate_json(row.profile_json) if row.profile_json else None
