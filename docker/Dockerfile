# Multi-stage Dockerfile for sca-agent.
# Verified 2026-12-02: no uv.lock committed -> use pip; no curl in slim -> use urllib.

# ── Builder ──────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# build-essential covers any sdist-only dep (e.g., edge pydantic-core)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy manifests + source (README required: pyproject references it)
COPY pyproject.toml README.md ./
COPY sca/ ./sca/

# Install into a portable venv the runtime stage will copy.
# Non-editable install: sca lands in site-packages, runtime needs no source copy.
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install ".[postgres,eval]"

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
