"""FR-AGT-03: confirm tokens are bound to the tool, arguments and state."""

from __future__ import annotations

import pytest

from textloom.core import confirm
from textloom.errors import ConflictError, ValidationError


def test_fr_agt_03_token_round_trip_and_binding() -> None:
    fp = {"profile": "a", "docs": [[1, "h"]]}
    tok = confirm.issue("start_extraction_job", {"workspace": "w"}, fp, now=1000)
    confirm.verify(tok, "start_extraction_job", {"workspace": "w"}, fp, now=1100)
    with pytest.raises(ConflictError):
        confirm.verify(
            tok, "start_extraction_job", {"workspace": "w"}, {**fp, "profile": "b"}, now=1100
        )
    with pytest.raises(ConflictError):
        confirm.verify(tok, "export_results", {"workspace": "w"}, fp, now=1100)
    with pytest.raises(ConflictError):
        confirm.verify(
            tok, "start_extraction_job", {"workspace": "w"}, fp, now=1000 + confirm.TTL_SECONDS + 1
        )
    with pytest.raises(ValidationError):
        confirm.verify("garbage", "start_extraction_job", {}, fp)
