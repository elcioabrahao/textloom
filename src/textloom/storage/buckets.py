"""One storage layer over fsspec for s3://, gs://, abfss:// and file:// (FR-DOC-01, ADR 0005).

Credentials come from environment variables named in the bucket configuration; agents never
pass them. Every access goes through :class:`Allowlist` first.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, cast

import fsspec  # pyright: ignore[reportMissingTypeStubs]

from textloom.config import BucketConfig
from textloom.errors import NotFoundError, UpstreamUnavailableError
from textloom.storage.allowlist import Allowlist, NormalisedUri

_PROTOCOL = {"file": "file", "s3": "s3", "gs": "gcs", "abfss": "abfs"}


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    uri: str
    size: int
    etag: str | None


class Storage:
    def __init__(self, allowlist: Allowlist) -> None:
        self.allowlist = allowlist
        self._fs: dict[str, Any] = {}

    def _filesystem(self, bucket: BucketConfig, scheme: str) -> Any:
        if bucket.name not in self._fs:
            options: dict[str, Any] = dict(bucket.storage_options_static)
            for option, env_name in bucket.storage_options.items():
                value = os.environ.get(env_name)
                if value is not None:
                    options[option] = value
            try:
                self._fs[bucket.name] = fsspec.filesystem(_PROTOCOL[scheme], **options)  # pyright: ignore[reportUnknownMemberType]
            except ImportError as exc:
                raise UpstreamUnavailableError(
                    f"no storage driver for {scheme}://",
                    hint="Install the 'cloud' extra (textloom-kg[cloud]) on the server and worker.",
                ) from exc
        return self._fs[bucket.name]

    def _resolve(self, uri: str) -> tuple[Any, NormalisedUri]:
        bucket, norm = self.allowlist.bucket_for(uri)
        return self._filesystem(bucket, norm.scheme), norm

    def list(self, uri: str) -> Iterator[ObjectInfo]:
        """List objects under a prefix (or the single object). Results are sorted by URI."""
        fs, norm = self._resolve(uri)
        try:
            if fs.isdir(norm.fs_path):
                found = cast(dict[str, dict[str, Any]], fs.find(norm.fs_path, detail=True))
            elif fs.exists(norm.fs_path):
                found = {norm.fs_path: cast(dict[str, Any], fs.info(norm.fs_path))}
            else:
                raise NotFoundError(
                    f"{uri} does not exist",
                    hint="Check the URI with the user; list_documents shows what is registered.",
                )
        except (PermissionError, OSError) as exc:
            if isinstance(exc, FileNotFoundError):
                raise NotFoundError(f"{uri} does not exist", hint="Check the URI.") from exc
            raise UpstreamUnavailableError(
                f"cannot list {uri}: {type(exc).__name__}",
                hint="The operator should check the bucket credentials and network access.",
            ) from exc
        for path in sorted(found):
            info = found[path]
            if info.get("type") == "directory":
                continue
            child = _child_uri(norm, path)
            # Re-check: symlinks inside an allowed folder may point outside it.
            self.allowlist.check(child)
            yield ObjectInfo(uri=child, size=int(info.get("size") or 0), etag=_etag(info))

    def read_bytes(self, uri: str, max_bytes: int | None = None) -> bytes:
        fs, norm = self._resolve(uri)
        try:
            with fs.open(norm.fs_path, "rb") as fh:
                data = fh.read() if max_bytes is None else fh.read(max_bytes + 1)
        except FileNotFoundError as exc:
            raise NotFoundError(f"{uri} does not exist", hint="Refresh the corpus.") from exc
        except (PermissionError, OSError) as exc:
            raise UpstreamUnavailableError(
                f"cannot read {uri}: {type(exc).__name__}",
                hint="The operator should check the bucket credentials and network access.",
            ) from exc
        return cast(bytes, data)


def _child_uri(root: NormalisedUri, fs_path: str) -> str:
    if root.scheme == "file":
        return f"file://{os.path.realpath(fs_path)}"
    return f"{root.scheme}://{fs_path}"


def _etag(info: dict[str, Any]) -> str | None:
    for key in ("ETag", "etag", "md5Hash", "version_id", "generation"):
        value = info.get(key)
        if value:
            return str(value).strip('"')
    mtime = info.get("mtime") or info.get("LastModified") or info.get("last_modified")
    return f"mtime:{mtime}" if mtime is not None else None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
