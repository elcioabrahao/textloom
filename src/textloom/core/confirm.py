"""Two-call confirm pattern (FR-AGT-03).

The first call of an expensive or external tool returns a preview and a ``confirm_token``.
The token is an HMAC over the tool name, its arguments and a fingerprint of the state the
preview was computed from (profile hash, pipeline hash, corpus snapshot, ...), with an expiry.
The second call must present the token; if the state changed in between, it is refused with
``conflict`` so the user sees a fresh preview before anything runs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any

from textloom.errors import ConflictError, ValidationError

_SECRET = os.environ.get("TEXTLOOM_CONFIRM_SECRET", "").encode() or os.urandom(32)
TTL_SECONDS = 600


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


def issue(
    tool: str, args: dict[str, Any], fingerprint: dict[str, Any], now: float | None = None
) -> str:
    exp = int((now or time.time()) + TTL_SECONDS)
    body = _canonical({"tool": tool, "args": args, "fp": fingerprint, "exp": exp})
    sig = hmac.new(_SECRET, body, hashlib.sha256).hexdigest()[:32]
    return f"{exp}.{sig}"


def verify(
    token: str,
    tool: str,
    args: dict[str, Any],
    fingerprint: dict[str, Any],
    now: float | None = None,
) -> None:
    try:
        exp_s, sig = token.split(".", 1)
        exp = int(exp_s)
    except ValueError as exc:
        raise ValidationError(
            "malformed confirm_token",
            hint="Call the tool without confirm_token to get a new preview.",
        ) from exc
    if (now or time.time()) > exp:
        raise ConflictError(
            "the confirm_token expired",
            hint="Call the tool again without confirm_token for a fresh preview.",
        )
    body = _canonical({"tool": tool, "args": args, "fp": fingerprint, "exp": exp})
    expected = hmac.new(_SECRET, body, hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(expected, sig):
        raise ConflictError(
            "the state changed since the preview (or the arguments differ)",
            hint="Call the tool again without confirm_token, show the new preview to the user, "
            "and confirm again.",
        )
