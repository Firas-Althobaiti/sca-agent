# syntax=docker/dockerfile:1
# Multi-stage build for sca-agent (Phase 5, Step 1).
#
# Stage 1 (builder): install the project with its production extras.
# The repo does not commit a uv.lock yet, so dependencies are installed with
# pip into a target directory. When a uv.lock lands, switch the install line to:
#   RUN pip install --no-cache-dir uv \
#       && uv sync --frozen --no-dev --extra postgres --extra eval --python /usr/local/bin/python
FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md ./
COPY sca ./sca
RUN pip install --no-cache-dir --target=/opt/sca-venv ".[postgres,eval]"

# Stage 2 (runtime): slim image, non-root user `sca` (uid 1000), healthcheck.
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/sca-venv \
    PATH=/opt/sca-venv/bin:$PATH
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 sca
WORKDIR /app
COPY --from=builder /opt/sca-venv /opt/sca-venv
COPY sca/ ./sca/
RUN chown -R sca:sca /app
USER sca
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1
CMD ["uvicorn", "sca.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
