"""Typed errors with an actionable hint (FR-AGT-04).

Every error a tool can return has a stable ``code`` and a ``hint`` that tells the agent (or the
user) what to do next. Tools convert these into MCP error results; the CLI prints them.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

ErrorCode = Literal[
    "not_found",
    "forbidden",
    "conflict",
    "validation_error",
    "unsupported_format",
    "needs_ocr",
    "licence_blocked",
    "upstream_unavailable",
    "rate_limited",
]


class TextloomError(Exception):
    """Base class. ``code`` is stable; ``hint`` is plain language and actionable."""

    code: ClassVar[ErrorCode] = "validation_error"

    def __init__(self, message: str, *, hint: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": self.code,
            "message": self.message,
            "hint": self.hint,
            "details": self.details,
        }

    def __str__(self) -> str:
        return f"{self.code}: {self.message} (hint: {self.hint})"


class NotFoundError(TextloomError):
    code = "not_found"


class ForbiddenError(TextloomError):
    code = "forbidden"


class ConflictError(TextloomError):
    code = "conflict"


class ValidationError(TextloomError):
    code = "validation_error"


class UnsupportedFormatError(TextloomError):
    code = "unsupported_format"


class NeedsOcrError(TextloomError):
    code = "needs_ocr"


class LicenceBlockedError(TextloomError):
    code = "licence_blocked"


class UpstreamUnavailableError(TextloomError):
    code = "upstream_unavailable"


class RateLimitedError(TextloomError):
    code = "rate_limited"


ERROR_CLASSES: dict[str, type[TextloomError]] = {
    cls.code: cls
    for cls in (
        NotFoundError,
        ForbiddenError,
        ConflictError,
        ValidationError,
        UnsupportedFormatError,
        NeedsOcrError,
        LicenceBlockedError,
        UpstreamUnavailableError,
        RateLimitedError,
    )
}
