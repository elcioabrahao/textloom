"""Download Text2KGBench data at a pinned commit (FR-LIC-03, ADR 0012).

The data is not redistributed by Textloom: it is downloaded at evaluation time into
``benchmarks/data/text2kgbench/<commit>/`` (git-ignored). The DBpedia-WebNLG part derives from
WebNLG 3.0 (CC BY-NC-SA 4.0); TekGen from CC BY-SA 2.0. Results committed by Textloom contain
numbers only.

Usage::

    uv run python benchmarks/fetch_text2kgbench.py [--dest benchmarks/data]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

COMMIT = "50a3d255371b8817cdff70fd88459ac82b339cfe"
URL = f"https://codeload.github.com/cenguix/Text2KGBench/zip/{COMMIT}"


def fetch(dest: Path) -> Path:
    target = dest / "text2kgbench" / COMMIT
    if (target / "data").exists():
        return target
    with urllib.request.urlopen(URL, timeout=300) as resp:
        blob = resp.read()
    digest = hashlib.sha256(blob).hexdigest()
    prefix = f"Text2KGBench-{COMMIT}/data/"
    tmp = target.with_suffix(".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for info in zf.infolist():
            if not info.filename.startswith(prefix) or info.is_dir():
                continue
            rel = Path(info.filename[len(prefix) :])
            if ".." in rel.parts:
                continue
            out = tmp / "data" / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(info))
    (tmp / "SOURCE.txt").write_text(
        f"Text2KGBench {COMMIT}\nzip sha256 {digest}\nDBpedia-WebNLG derives from WebNLG 3.0 "
        "(CC BY-NC-SA 4.0); TekGen part from CC BY-SA 2.0. Not redistributable here.\n",
        encoding="utf-8",
    )
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dest", type=Path, default=Path("benchmarks/data"))
    args = parser.parse_args()
    print(fetch(args.dest))


if __name__ == "__main__":
    main()
