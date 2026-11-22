"""Tests for sca.config.Settings / get_settings()."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sca.config import Settings, get_settings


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
    assert s.openai_api_key is None
    assert s.langchain_tracing_v2 is False
    assert s.langsmith_project == "sca-agent"
    assert s.sca_fixture_dir == "sca/clients/fixtures"
    assert s.sca_artifact_dir == "artifacts"


def test_settings_loads_from_dotenv_file(tmp_path, monkeypatch) -> None:
    (tmp_path / ".env").write_text("SCA_BACKEND=live\nSCA_SAFETY_STOCK_DAYS=30\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    s = Settings()
    assert s.sca_backend == "live"
    assert s.sca_safety_stock_days == 30
    assert s.sca_checkpointer == "sqlite"  # untouched default preserved


def test_settings_invalid_literal_raises_validation_error(monkeypatch) -> None:
    # All fields have defaults, so no var is "required"; the applicable
    # ValidationError case is an invalid Literal value.
    monkeypatch.setenv("SCA_BACKEND", "bogus")
    with pytest.raises(ValidationError):
        Settings()


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    try:
        assert get_settings() is get_settings()
    finally:
        get_settings.cache_clear()
