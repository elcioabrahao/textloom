# Textloom images (NFR-DEP-01/02). Build from the repository root:
#   docker build -f deploy/Dockerfile --target server -t textloom-server .
#   docker build -f deploy/Dockerfile --target worker -t textloom-worker .
# The server image has no NLP dependencies (TC-12); the worker has spaCy, GLiNER, Docling.

FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM python:3.12.16-slim AS base
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    TEXTLOOM_CONFIG_FILE=/config/textloom.yaml \
    TEXTLOOM_MODEL_CACHE=/models \
    TEXTLOOM_CACHE_DIR=/data/cache
RUN useradd --create-home --uid 10001 textloom && mkdir -p /data /models /config \
    && chown textloom /data /models
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./

FROM base AS server
RUN uv sync --frozen --no-install-project --no-default-groups \
        --extra postgres --extra cloud
COPY src ./src
RUN uv sync --frozen --no-default-groups --extra postgres --extra cloud
USER textloom
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=12 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
CMD ["sh", "-c", "textloom db-upgrade && exec textloom serve --transport http --host 0.0.0.0 --port 8080"]

FROM base AS worker
RUN uv sync --frozen --no-install-project --no-default-groups --group models \
        --extra nlp --extra postgres --extra cloud
COPY src ./src
RUN uv sync --frozen --no-default-groups --group models --extra nlp --extra postgres --extra cloud
USER textloom
EXPOSE 9464
CMD ["textloom", "worker", "--metrics-port", "9464"]
