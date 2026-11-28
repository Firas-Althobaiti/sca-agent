"""Unit tests for sca.config.Settings — defaults, .env loading, cache behavior.

IMPORTANT: CI sets SCA_CHECKPOINTER=postgres and DATABASE_URL as job-level
env vars (for the Postgres integration tests). Tests asserting code defaults
must clear those env vars first, or they fail only in CI.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sca.config import Settings, get_settings

# Every env var the CI test job sets that could shadow a code default.
_CI_ENV_VARS = (
    "SCA_BACKEND",
    "SCA_CHECKPOINTER",
    "SCA_LLM",
    "DATABASE_URL",
    "OPENAI_API_KEY",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "SCA_ERP_BASE_URL",
    "SCA_FREIGHT_BASE_URL",
    "SCA_FREIGHT_API_KEY",
    "SCA_SANCTIONS_BASE_URL",
    "SCA_RISK_BASE_URL",
)


@pytest.fixture(autouse=True)
def _clear_settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear CI-injected env vars and settings cache before every test."""
    for name in _CI_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()


def test_settings_defaults() -> None:
    s = Settings()
    assert s.sca_backend == "mock"
    assert s.sca_checkpointer == "sqlite"
    assert s.sca_llm == "mock"
    assert s.sca_safety_stock_days == 21
    assert s.sca_supplier_concentration_threshold == 0.40
    assert s.sca_data_staleness_sla_minutes == 15
    assert s.sca_hitl_confidence_floor == 0.75
    assert s.database_url is None
    assert s.langchain_tracing_v2 is False


def test_settings_loads_from_dotenv_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("SCA_BACKEND=live\nSCA_SAFETY_STOCK_DAYS=30\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    s = Settings()
    assert s.sca_backend == "live"
    assert s.sca_safety_stock_days == 30
    assert s.sca_checkpointer == "sqlite"  # untouched code default preserved


def test_get_settings_is_cached() -> None:
    a = get_settings()
    b = get_settings()
    assert a is b


def test_settings_validation_error_on_bad_literal() -> None:
    with pytest.raises(ValidationError):
        Settings(sca_backend="invalid")  # type: ignore[arg-type]
