"""Structured logging for sca-agent.

Development (default, ``SCA_ENV=development``): human-readable console output
via structlog's ``ConsoleRenderer``. Production (``SCA_ENV=production``):
single-line JSON objects via ``JSONRenderer`` — one object per line, suitable
for log aggregation.

Call ``configure_logging()`` once at process start, then use ``get_logger()``.
No ``print`` anywhere in the package (agent contract).

Phase-0 note: the env fallback below is centralized here as a temporary
stand-in; from the config phase onward it moves to ``sca.config.Settings``
(the contract forbids other modules reading ``os.environ`` directly).
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog

__all__ = ["configure_logging", "get_logger"]

_DEFAULT_LEVEL = "INFO"


def _env(name: str, default: str) -> str:
    """Single sanctioned env read (Phase 0 stand-in for sca.config.Settings)."""
    return os.environ.get(name, default)


def configure_logging(
    *,
    level: str | None = None,
    json_logs: bool | None = None,
) -> None:
    """Configure structlog + stdlib logging. Idempotent.

    Args:
        level: Log level name (default: ``SCA_LOG_LEVEL`` or ``INFO``).
        json_logs: Force JSON (True) or console (False) rendering. When None,
            JSON is chosen iff ``SCA_ENV=production``.
    """
    if json_logs is None:
        json_logs = _env("SCA_ENV", "development").strip().lower() == "production"
    resolved_level = (level or _env("SCA_LOG_LEVEL", _DEFAULT_LEVEL)).upper()

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    renderer: structlog.typing.Processor
    if json_logs:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=[*processors, renderer],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(
        stream=sys.stdout,
        level=getattr(logging, resolved_level, logging.INFO),
        format="%(message)s",
        force=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger for ``name`` (default: root logger)."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
