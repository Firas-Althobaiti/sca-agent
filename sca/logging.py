"""Structured logging for sca-agent.

Development (default, ``SCA_ENV=development``): human-readable console output
via structlog's ``ConsoleRenderer``. Production (``SCA_ENV=production``):
single-line JSON objects via ``JSONRenderer`` — one object per line, suitable
for log aggregation.

Call ``configure_logging()`` once at process start, then use ``get_logger()``.
No ``print`` anywhere in the package (agent contract). Environment-derived
values come from ``sca.config.get_settings()`` — per the contract, no module
reads the process environment directly.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from sca.config import get_settings

__all__ = ["configure_logging", "get_logger"]


def configure_logging(
    *,
    level: str | None = None,
    json_logs: bool | None = None,
) -> None:
    """Configure structlog + stdlib logging. Idempotent.

    Args:
        level: Log level name (default: ``Settings.sca_log_level``).
        json_logs: Force JSON (True) or console (False) rendering. When None,
            JSON is chosen iff ``Settings.sca_env == "production"``.
    """
    settings = get_settings()
    if json_logs is None:
        json_logs = settings.sca_env.strip().lower() == "production"
    resolved_level = (level or settings.sca_log_level).upper()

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
