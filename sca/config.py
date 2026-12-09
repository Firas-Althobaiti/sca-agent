"""Configuration for sca-agent.

Agent contract: this is the ONLY module that reads environment variables —
via pydantic-settings `BaseSettings` (env vars map case-insensitively, e.g.
`SCA_BACKEND` -> `sca_backend`; `.env` file is supported). Every other module
calls `get_settings()`; no module reads `os.environ` directly.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

__all__ = ["Settings", "get_checkpointer", "get_settings", "probe_checkpointer"]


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

    # --- approvals auth: OIDC (required only when sca_env != "development") ---
    sca_oidc_issuer: str | None = None
    sca_oidc_audience: str | None = None
    sca_oidc_jwks_uri: str | None = None
    sca_oidc_role_claim: str = "role"

    # --- observability (LangSmith) ---
    langchain_tracing_v2: bool = False
    langsmith_api_key: str | None = None
    langsmith_project: str = "sca-agent"

    # --- paths ---
    sca_fixture_dir: str = "sca/clients/fixtures"
    sca_artifact_dir: str = "artifacts"
    sca_checkpoint_sqlite_path: str = "artifacts/checkpoints.sqlite3"
    sca_side_effect_sqlite_path: str = "artifacts/side_effects.sqlite3"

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


async def get_checkpointer(settings: Settings) -> BaseCheckpointSaver[Any]:
    """Factory for the LangGraph checkpointer selected by ``SCA_CHECKPOINTER``.

    Async on purpose: the async savers (``AsyncSqliteSaver`` /
    ``AsyncPostgresSaver``) bind to the running event loop at construction, and
    every node in this repo is ``async def``, so graphs are always driven with
    ``ainvoke``. The in-memory saver is intentionally NOT offered here — it is
    allowed only inside ``tests/``.

    - ``sqlite`` (default) -> ``AsyncSqliteSaver`` at ``SCA_CHECKPOINT_SQLITE_PATH``
      (single connection; health-probed via :func:`probe_checkpointer`).
    - ``postgres`` -> ``AsyncPostgresSaver`` over the SHARED process-wide
      ``AsyncConnectionPool`` from :mod:`sca.clients.checkpoint_pool`
      (min 2 / max 10). The pool re-opens broken connections on checkout, so a
      DB restart is survived without a process restart (Phase 6 pilot blocker).

    ``setup()`` is idempotent (``CREATE TABLE IF NOT EXISTS``) and runs through
    :func:`sca.clients.checkpoint_pool.run_with_retry`, so a transient
    ``OperationalError`` during startup is retried with backoff.
    """
    if settings.sca_checkpointer == "sqlite":
        import aiosqlite
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        Path(settings.sca_checkpoint_sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        sqlite_conn = await aiosqlite.connect(settings.sca_checkpoint_sqlite_path)
        sqlite_saver = AsyncSqliteSaver(sqlite_conn)
        await sqlite_saver.setup()
        return cast("BaseCheckpointSaver[Any]", sqlite_saver)

    if settings.sca_checkpointer == "postgres":
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        from sca.clients.checkpoint_pool import get_pool, run_with_retry

        if not settings.database_url:
            raise ValueError("SCA_CHECKPOINTER=postgres requires DATABASE_URL to be set")
        pool = await get_pool(settings.database_url)
        pg_saver = AsyncPostgresSaver(pool)
        await run_with_retry(pg_saver.setup)
        return cast("BaseCheckpointSaver[Any]", pg_saver)

    raise ValueError(f"unknown sca_checkpointer: {settings.sca_checkpointer!r}")


async def probe_checkpointer(settings: Settings, saver: BaseCheckpointSaver[Any]) -> None:
    """Run ``SELECT 1`` through the saver's connection; raise on failure.

    Used by ``/health`` (2s timeout there). Postgres probes go through the
    shared pool with OperationalError retry — and the pool is REBUILT if it
    was closed (DB restart), so the probe reconnects instead of failing.
    sqlite probes the saver's single aiosqlite connection directly.
    """
    if settings.sca_checkpointer == "postgres":
        from sca.clients.checkpoint_pool import get_pool, run_with_retry

        if not settings.database_url:
            raise ValueError("SCA_CHECKPOINTER=postgres requires DATABASE_URL to be set")
        pool = await get_pool(settings.database_url)

        async def _select1() -> None:
            async with pool.connection() as conn:
                await conn.execute("SELECT 1")

        await run_with_retry(_select1)
        return

    conn = getattr(saver, "conn", None)
    if conn is None:
        raise RuntimeError("checkpointer has no .conn to probe")
    await conn.execute("SELECT 1")
