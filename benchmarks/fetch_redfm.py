"""Download RED^fm and SRED^fm test data at pinned revisions (FR-EVAL-01, ADR 0012, ADR 0028).

RED^fm (Babelscape, ACL 2023) is relation extraction on natively written Wikipedia text in
seven languages (ar, de, en, es, fr, it, zh), with Wikidata-aligned triples revised by human
annotators. SRED^fm is its larger, automatically filtered sibling; Textloom reads only its
Russian and Hindi files (silver). Both are CC BY-SA 4.0. Textloom does not redistribute them:
they are downloaded at evaluation time into ``benchmarks/data/redfm/<revision>/`` (git-ignored)
and committed results contain numbers only.

Files: ``test.<lang>.jsonl`` per language, ``dev.<lang>.jsonl`` (few-shot examples for the
llm-only baseline) and RED^fm's ``train`` files for de, en, es, fr and it (the benchmark
ontology's domains and ranges are derived from them, never from test data).

Usage::

    uv run python benchmarks/fetch_redfm.py [--dest benchmarks/data]
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path

REDFM = ("Babelscape/REDFM", "eae75dc9bde14d1172351423bcbb82c5b9a94f66")
SREDFM = ("Babelscape/SREDFM", "2732d2834e12e36510aeb2a468163ea2642d55db")
GOLD_LANGUAGES = ("ar", "de", "en", "es", "fr", "it", "zh")
SILVER_LANGUAGES = ("ru", "hi")
TRAIN_LANGUAGES = ("de", "en", "es", "fr", "it")


def _files() -> list[tuple[tuple[str, str], str, str]]:
    """(dataset, remote path, local name)."""
    out: list[tuple[tuple[str, str], str, str]] = []
    for lang in GOLD_LANGUAGES:
        out += [
            (REDFM, f"data/{split}.{lang}.jsonl", f"{split}.{lang}.jsonl")
            for split in ("test", "dev")
        ]
    for lang in TRAIN_LANGUAGES:
        out.append((REDFM, f"data/train.{lang}.jsonl", f"train.{lang}.jsonl"))
    for lang in SILVER_LANGUAGES:
        out += [
            (SREDFM, f"data/{split}.{lang}.jsonl", f"{split}.{lang}.jsonl")
            for split in ("test", "dev")
        ]
    return out


def fetch(dest: Path) -> Path:
    target = dest / "redfm" / REDFM[1][:12]
    if (target / "SOURCE.txt").exists():
        return target
    tmp = target.with_suffix(".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    lines = []
    for (repo, rev), remote, local in _files():
        url = f"https://huggingface.co/datasets/{repo}/resolve/{rev}/{remote}"
        req = urllib.request.Request(url, headers={"User-Agent": "textloom-benchmark/0.1"})
        with urllib.request.urlopen(req, timeout=600) as resp:
            blob = resp.read()
        (tmp / local).write_bytes(blob)
        lines.append(f"{repo}@{rev} {remote} sha256 {hashlib.sha256(blob).hexdigest()}")
    (tmp / "SOURCE.txt").write_text(
        "\n".join(lines)
        + "\nRED^fm and SRED^fm (Babelscape), CC BY-SA 4.0. Not redistributed here.\n",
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
