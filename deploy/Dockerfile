# Textloom images (NFR-DEP-01/02; ADR 0026). Build from the repository root:
#   docker build -f deploy/Dockerfile --target server -t textloom .
#   docker buildx build -f deploy/Dockerfile --target worker \
#       --platform linux/amd64,linux/arm64 -t textloom-worker:cpu .
#   docker buildx build -f deploy/Dockerfile --target worker-gpu \
#       --platform linux/amd64 -t textloom-worker:gpu .
# Add `--sbom=true --provenance=mode=max` to attach an SBOM and provenance (CI does).
# The server image has no NLP dependencies (TC-12); the workers have spaCy, GLiNER, Docling.
# CPU workers use CPU PyTorch (ADR 0020); the GPU worker swaps in the CUDA 13 build pinned in
# deploy/gpu-torch.txt and needs an NVIDIA driver that supports CUDA 13 (R580 or later).

FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

FROM python:3.12.16-slim AS base
# The repository URL comes from CI (github.server_url/github.repository).
ARG SOURCE_URL=""
LABEL org.opencontainers.image.source="${SOURCE_URL}" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.description="Textloom: ontology-guided extraction over MCP"
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    TEXTLOOM_CONFIG_FILE=/config/textloom.yaml \
    TEXTLOOM_MODEL_CACHE=/models \
    TEXTLOOM_CACHE_DIR=/data/cache
# Debian security updates: the slim tag lags behind fixed packages (openssl, zstd), and the
# CI scan fails on fixed CRITICAL/HIGH vulnerabilities (NFR-SEC-09).
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 textloom && mkdir -p /data /models /config \
    && chown textloom /data /models
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./

FROM base AS server
RUN uv sync --frozen --no-install-project --no-default-groups \
        --extra postgres --extra cloud --extra otel
COPY src ./src
RUN uv sync --frozen --no-default-groups --extra postgres --extra cloud --extra otel
USER textloom
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=12 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
CMD ["sh", "-c", "textloom db-upgrade && exec textloom serve --transport http --host 0.0.0.0 --port 8080"]

FROM base AS worker-deps
RUN uv sync --frozen --no-install-project --no-default-groups --group models \
        --extra nlp --extra postgres --extra cloud --extra otel
COPY src ./src
RUN uv sync --frozen --no-default-groups --group models --extra nlp --extra postgres --extra cloud --extra otel

FROM worker-deps AS worker
ENV TEXTLOOM_DEVICE=cpu
USER textloom
EXPOSE 9464
CMD ["textloom", "worker", "--metrics-port", "9464"]

FROM worker-deps AS worker-gpu
COPY deploy/gpu-torch.txt /tmp/gpu-torch.txt
# Same torch/torchvision versions as uv.lock, CUDA build; every wheel pinned by hash.
RUN uv pip install --python /opt/venv/bin/python --require-hashes --no-deps \
        --reinstall-package torch --reinstall-package torchvision -r /tmp/gpu-torch.txt \
    && rm /tmp/gpu-torch.txt
ENV TEXTLOOM_DEVICE=auto \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER textloom
EXPOSE 9464
CMD ["textloom", "worker", "--metrics-port", "9464"]
