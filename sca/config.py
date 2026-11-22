"""Configuration for sca-agent.

Agent contract: this is the ONLY module that reads environment variables —
via pydantic-settings `BaseSettings` (env vars map case-insensitively, e.g.
`SCA_BACKEND` -> `sca_backend`; `.env` file is supported). Every other module
calls `get_settings()`; no module reads `os.environ` directly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["Settings", "get_settings"]


class Settings(BaseSettings):
    """Runtime configuration for sca-agent."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- backend / checkpointer / LLM (ADR-003) ---
    sca_backend: Literal["mock", "live"] = "mock"
    sca_checkpointer: Literal["sqlite", "postgres"] = "sqlite"
    sca_llm: Literal["mock", "openai"] = "mock"

    # --- decision thresholds ---
    sca_safety_stock_days: int = 21
    sca_supplier_concentration_threshold: float = 0.40
    sca_data_staleness_sla_minutes: int = 15
    sca_hitl_confidence_floor: float = 0.75

    # --- secrets / connections (never hardcode; .env only, gitignored) ---
    database_url: str | None = None
    openai_api_key: str | None = None

    # --- observability (LangSmith) ---
    langchain_tracing_v2: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "sca-agent"

    # --- paths ---
    sca_fixture_dir: str = "sca/clients/fixtures"
    sca_artifact_dir: str = "artifacts"

    # --- live backend endpoints (used only when sca_backend="live") ---
    sca_erp_base_url: str = "http://erp.internal"
    sca_freight_base_url: str = "https://api.freight.example.com"
    sca_freight_api_key: str | None = None
    sca_sanctions_base_url: str = "https://api.sanctions.example.com"
    sca_risk_base_url: str = "https://api.risk.example.com"

    # --- logging (read here so sca.logging never touches os.environ) ---
    sca_env: str = "development"
    sca_log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide cached `Settings` instance."""
    return Settings()
