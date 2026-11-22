"""Tests for sca.logging: structlog JSON in production, console in dev."""

from __future__ import annotations

import structlog

from sca.logging import configure_logging, get_logger


def test_json_renderer_in_production() -> None:
    configure_logging(json_logs=True)
    processors = structlog.get_config()["processors"]
    assert any(isinstance(p, structlog.processors.JSONRenderer) for p in processors)


def test_console_renderer_in_development() -> None:
    configure_logging(json_logs=False)
    processors = structlog.get_config()["processors"]
    assert any(isinstance(p, structlog.dev.ConsoleRenderer) for p in processors)


def test_get_logger_returns_usable_bound_logger() -> None:
    configure_logging(json_logs=True, level="DEBUG")
    log = get_logger("sca.test")
    assert hasattr(log, "info")
    log.info("smoke", key="value")  # must not raise
