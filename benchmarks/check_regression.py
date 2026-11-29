"""Fail CI when F1 drops by more than 2 points against the committed baseline (FR-EVAL-06).

Usage: python benchmarks/check_regression.py CURRENT.json BASELINE.json [--tolerance 0.02]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("current", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--tolerance", type=float, default=0.02)
    args = parser.parse_args()
    current = json.loads(args.current.read_text())["systems"]
    baseline = json.loads(args.baseline.read_text())["systems"]
    failed = False
    for system, base in sorted(baseline.items()):
        if system not in current:
            continue
        drop = base["f1"] - current[system]["f1"]
        status = "FAIL" if drop > args.tolerance else "ok"
        print(
            f"{system}: baseline {base['f1']:.4f} current {current[system]['f1']:.4f} "
            f"drop {drop:+.4f} {status}"
        )
        failed = failed or drop > args.tolerance
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
