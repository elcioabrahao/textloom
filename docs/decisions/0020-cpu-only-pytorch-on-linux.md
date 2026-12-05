# 0020. CPU-only PyTorch on Linux

- Status: accepted
- Date: 2026-12-05
- Requirements: NFR-DEP-01, NFR-DEP-02, TC-12

## Context

The worker image built in M2 item 13 was 21.6 GB (7.5 GB compressed). PyTorch 2.15.0 from PyPI
pulls the CUDA 13 runtime (`nvidia-*`, `triton`) on Linux x86_64 and aarch64. Textloom's
default models (spaCy, GLiNER, Docling layout) run on CPU, and the dev stack and CI have no GPU.

## Decision

`torch` and `torchvision` are listed in the `nlp` extra (they were already transitive
requirements of Docling, GLiNER and sentence-transformers) so that `[tool.uv.sources]` can take
them from the explicit index `https://download.pytorch.org/whl/cpu` when
`sys_platform == 'linux'`. macOS and Windows keep the PyPI wheels, which are already CPU (or
MPS) builds. The locked versions stay the same (`2.15.0+cpu`, `0.29.2+cpu` on Linux).

Alternatives: installing torch with `uv pip` in the Dockerfile before `uv sync` (the frozen
lock would reinstall the CUDA build); a separate lock for the image (two locks to keep in step).

## Consequences

- Worker image: 21.6 GB → 5.2 GB (1.18 GB compressed). The compose smoke run passes (15/15
  documents) on the new image.
- `uv sync` on Linux (CI, developers) installs CPU PyTorch.
- Published metadata only gains `torch` and `torchvision` ranges; `[tool.uv.sources]` is not
  published, so `pip install textloom-kg[nlp]` still gets PyPI's PyTorch, with CUDA. A GPU
  worker image, if ever needed, is a separate build target with its own source override.
