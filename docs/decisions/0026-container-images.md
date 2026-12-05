# 0026. Container images: CPU multi-arch, GPU worker, SBOM and scanning

- Status: accepted
- Date: 2026-12-05
- Requirements: NFR-DEP-01, NFR-DEP-02, NFR-SEC-09, TC-12; ADR 0020

## Context

NFR-DEP-01 asks for three OCI images: `textloom` (server, no NLP dependencies),
`textloom-worker:cpu` (multi-arch) and `textloom-worker:gpu` (CUDA, amd64), non-root, with an
SBOM. NFR-SEC-09 asks for container scanning in CI. ADR 0020 made Linux installs use CPU
PyTorch from the PyTorch CPU index, so the lock has no CUDA build. The models run on CPU only
(`device="cpu"` hard-coded in linking; GLiNER never moved to a device).

## Decision

- **One Dockerfile, four targets** (`deploy/Dockerfile`): `server`, `worker-deps` (shared),
  `worker` (CPU) and `worker-gpu`. All run as uid 10001.
- **CPU worker, multi-arch**: the locked CPU wheels exist for `manylinux_2_28` x86_64 and
  aarch64, so the same target builds for `linux/amd64` and `linux/arm64`.
- **GPU worker**: the `worker` environment, then `torch` and `torchvision` reinstalled from
  `deploy/gpu-torch.txt`: the same versions as `uv.lock`, PyPI's Linux x86_64 build (CUDA 13
  runtime in `nvidia-*` wheels), compiled with `uv pip compile --generate-hashes` against the
  lock's other pins so shared dependencies do not move, installed `--require-hashes
  --no-deps`. No CUDA base image: the wheels carry the runtime; the host needs an NVIDIA
  driver for CUDA 13 (R580 or later) and the NVIDIA container toolkit. A second lock was
  rejected (two locks to keep in step); a `[tool.uv.sources]` override cannot vary by image.
  To regenerate after a torch upgrade: `uv export` the worker extras without torch as
  constraints, then `uv pip compile deploy/gpu-torch.in -c <constraints>
  --python-platform x86_64-manylinux_2_28 --python-version 3.12 --generate-hashes`.
- **Device setting** `TEXTLOOM_DEVICE` (`cpu` default, `cuda`, `auto`): GLiNER and the
  embedding model load on it; `auto` picks CUDA when torch sees a GPU. The GPU image sets
  `auto`. Docling keeps its own CPU settings (the default `native` PDF pipeline uses no
  layout model).
- **CI** (`ci.yml`, job `images`): builds each target for amd64 and loads it; checks non-root
  and, for the server, that torch is not imported (TC-12); scans with Trivy 0.77.0 (Apache-2.0,
  run as its official container) failing on fixed CRITICAL/HIGH vulnerabilities, with
  accepted findings listed in `.trivyignore` with a reason; writes a CycloneDX SBOM as a build
  artifact. Pull requests build the server and CPU worker; `main` also builds the arm64 CPU
  worker (QEMU) and the GPU worker.
- **Release** (`release-images.yml`): only on a `v*` tag or by hand. Pushes to GHCR with
  BuildKit's SBOM and provenance attestations (`sbom: true`, `provenance: mode=max`), then
  scans the pushed digest. Tags: `textloom:<version>` and `latest`;
  `textloom-worker:<version>-cpu` and `cpu`; `textloom-worker:<version>-gpu` and `gpu`.
  Creating the tag is the owner's step at release (M3 item 10).
- The image's source label comes from CI (`SOURCE_URL` build argument).

## Consequences

- Models are not baked into the images; NFR-DEP-02 is met with the model cache volume and
  `textloom models download` (`TEXTLOOM_ENV=production` forbids runtime downloads).
- The GPU image is large (CUDA runtime wheels); CI frees runner disk space first and builds it
  only on `main`.
- GPU inference is not tested in CI (no GPU runner); CI checks that the CUDA build imports.
