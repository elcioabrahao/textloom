"""Textloom: ontology-guided knowledge extraction from documents, served over MCP."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("textloom-kg")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0"
