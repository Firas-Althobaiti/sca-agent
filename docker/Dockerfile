# Multi-stage Dockerfile for sca-agent.
# uv.lock is committed -> builder installs pinned deps via `uv sync --frozen`.
# Runtime is python:3.12-slim: no curl there, so the HEALTHCHECK uses urllib.

# ── Builder ──────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

# build-essential covers any sdist-only dep (e.g., edge pydantic-core)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

# Copy manifests + lockfile + source (README required: pyproject references it)
COPY pyproject.toml uv.lock README.md ./
COPY sca/ ./sca/

# Reproducible pinned install into a portable venv the runtime stage copies.
# Non-editable: sca lands in site-packages, runtime needs no source copy.
RUN UV_PROJECT_ENVIRONMENT=/opt/venv \
    uv sync --frozen --no-editable --extra postgres --extra eval --python /usr/local/bin/python

# ── Runtime ──────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

RUN groupadd --gid 1000 sca \
    && useradd --uid 1000 --gid sca --shell /bin/bash --create-home sca

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER sca
EXPOSE 8000

# python:3.12-slim has no curl -- use urllib (raises on non-2xx -> non-zero exit)
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"

CMD ["uvicorn", "sca.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
