"""Bucket allowlist (FR-DOC-02, NFR-SEC-06).

Agents may only reference URIs inside buckets/prefixes configured by the operator. Anything
else is ``forbidden``. URIs are normalised before the check, so ``..`` segments, duplicate
slashes and (for ``file://``) symlinks cannot escape an allowed prefix.
"""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from textloom.config import BucketConfig
from textloom.errors import ForbiddenError, ValidationError

SCHEMES = ("file", "s3", "gs", "abfss")


@dataclass(frozen=True, slots=True)
class NormalisedUri:
    scheme: str
    netloc: str
    path: str

    def __str__(self) -> str:
        if self.scheme == "file":
            return f"file://{self.path}"
        return f"{self.scheme}://{self.netloc}{self.path}"

    @property
    def fs_path(self) -> str:
        """Path as fsspec expects it for this scheme."""
        if self.scheme == "file":
            return self.path
        return f"{self.netloc}{self.path}"


def normalise(uri: str) -> NormalisedUri:
    """Parse and normalise a URI; reject unknown schemes and traversal outside the root."""
    if any(ch in uri for ch in ("\x00", "\n", "\r")):
        raise ValidationError("URI contains control characters", hint="Pass a plain URI.")
    parts = urlsplit(uri)
    scheme = parts.scheme.lower()
    if scheme not in SCHEMES:
        raise ValidationError(
            f"unsupported URI scheme {parts.scheme!r}",
            hint="Use s3://, gs://, abfss:// or file:// URIs inside an allowed bucket.",
        )
    if parts.query or parts.fragment:
        raise ValidationError(
            "URI must not have a query or fragment", hint="Pass the object URI only."
        )
    raw_path = unquote(parts.path) or "/"
    trailing = raw_path.endswith("/")
    if scheme == "file":
        if parts.netloc not in ("", "localhost"):
            raise ValidationError("file:// URIs must be local", hint="Use file:///absolute/path.")
        path = os.path.realpath(raw_path)
        netloc = ""
    else:
        if not parts.netloc:
            raise ValidationError(f"{scheme}:// URI has no bucket", hint="Use scheme://bucket/key.")
        path = posixpath.normpath("/" + raw_path.lstrip("/"))
        netloc = parts.netloc
    if path != "/" and trailing:
        path += "/"
    return NormalisedUri(scheme=scheme, netloc=netloc, path=path)


def _within(candidate: NormalisedUri, root: NormalisedUri) -> bool:
    if (candidate.scheme, candidate.netloc) != (root.scheme, root.netloc):
        return False
    root_path = root.path.rstrip("/")
    cand = candidate.path.rstrip("/")
    return root_path == "" or cand == root_path or cand.startswith(root_path + "/")


class Allowlist:
    def __init__(self, buckets: tuple[BucketConfig, ...]) -> None:
        self._buckets = buckets
        self._roots = [(b, normalise(b.uri)) for b in buckets]

    @property
    def buckets(self) -> tuple[BucketConfig, ...]:
        return self._buckets

    def bucket_for(self, uri: str) -> tuple[BucketConfig, NormalisedUri]:
        """Return the bucket that contains ``uri`` or raise ``forbidden``."""
        norm = normalise(uri)
        for bucket, root in self._roots:
            if _within(norm, root):
                return bucket, norm
        raise ForbiddenError(
            f"{uri} is outside the allowed buckets",
            hint=(
                "Use a URI inside one of the allowed buckets listed by get_server_info; an "
                "operator must add new buckets to the configuration."
            ),
            details={"uri": uri, "allowed": [b.uri for b in self._buckets]},
        )

    def check(self, uri: str) -> NormalisedUri:
        return self.bucket_for(uri)[1]
