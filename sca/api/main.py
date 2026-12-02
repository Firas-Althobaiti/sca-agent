"""Uvicorn entrypoint for the container: ``uvicorn sca.api.main:app`` (Phase 5).

Thin alias so the Docker image CMD (and local runs) use a stable module path;
the app itself is built in :mod:`sca.api.app`.
"""

from __future__ import annotations

from sca.api.app import app

__all__ = ["app"]
