"""DEV ONLY: create the sample bucket and upload the fixture corpus (NFR-DEP-03).

Runs in the Textloom server image (s3fs from the `cloud` extra). Idempotent.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import s3fs

BUCKET, PREFIX = "textloom-docs", "cigars"
SRC = Path(os.environ.get("SEED_DIR", "/seed/docs"))


def main() -> None:
    fs = s3fs.S3FileSystem(
        key=os.environ["AWS_ACCESS_KEY_ID"],
        secret=os.environ["AWS_SECRET_ACCESS_KEY"],
        endpoint_url=os.environ["TEXTLOOM_S3_ENDPOINT"],
    )
    for attempt in range(30):  # the S3 gateway starts after the master and volume servers
        try:
            if not fs.exists(BUCKET):
                fs.mkdir(BUCKET)
            break
        except Exception as exc:
            print(f"waiting for S3 ({type(exc).__name__}), attempt {attempt + 1}", flush=True)
            time.sleep(2)
    else:
        sys.exit("S3 endpoint not ready")
    files = sorted(p for p in SRC.iterdir() if p.suffix in (".txt", ".pdf", ".docx"))
    for p in files:
        fs.put_file(str(p), f"{BUCKET}/{PREFIX}/{p.name}")
    print(f"seeded {len(files)} documents into s3://{BUCKET}/{PREFIX}/", flush=True)


if __name__ == "__main__":
    main()
