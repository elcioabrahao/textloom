"""Subprocess entry point for parsing PDF/DOCX in isolation (NFR-SEC-04).

``python -m textloom.stages.parse_worker REQUEST_JSON_PATH`` reads a request, parses, and
prints one JSON object on stdout (the parent enforces the timeout and memory limit): either
``{"ok": true, "document": {...}}`` or ``{"ok": false, "error": code, "message": ...}``.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sys
from pathlib import Path


def main() -> int:
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    logging.disable(logging.WARNING)
    try:
        from textloom.stages.parse_docling import parse_docling

        with contextlib.redirect_stdout(sys.stderr):
            doc = parse_docling(
                Path(request["path"]),
                uri=request["uri"],
                sha256=request["sha256"],
                media_type=request["media_type"],
                pdf_pipeline=request.get("pdf_pipeline", "native"),
            )
    except ImportError as exc:
        print(json.dumps({"ok": False, "error": "missing_dependency", "message": str(exc)}))
        return 0
    except MemoryError:
        print(json.dumps({"ok": False, "error": "memory", "message": "memory limit exceeded"}))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {"ok": False, "error": "parse_failed", "message": f"{type(exc).__name__}: {exc}"}
            )
        )
        return 0
    print(json.dumps({"ok": True, "document": doc.model_dump(mode="json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
