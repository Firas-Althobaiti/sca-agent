"""Idempotent side-effect execution (SI-1, ADR-002).

This module is the ONLY place in the codebase that performs (or simulates)
side-effecting writes; per SI-1 it is callable only from
``sca/nodes/execute.py``, which must hold a recorded approval first.

Idempotency: every execution is keyed by ``idempotency_key`` (computed by the
caller as ``sha256(thread_id + canonical_json(action))``) in a durable store —
SQLite when ``SCA_CHECKPOINTER=sqlite``, Postgres when
``SCA_CHECKPOINTER=postgres``. A duplicate key returns the prior result
verbatim without re-executing the effect.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from sca.config import Settings, get_settings

__all__ = [
    "IdempotencyStore",
    "PostgresIdempotencyStore",
    "SqliteIdempotencyStore",
    "execute_side_effect",
    "get_idempotency_store",
]

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS idempotency_keys ("
    "  key TEXT PRIMARY KEY,"
    "  result TEXT NOT NULL,"
    "  created_at TEXT NOT NULL"
    ")"
)


class IdempotencyStore(Protocol):
    """Durable key -> result store backing :func:`execute_side_effect`."""

    def get(self, key: str) -> dict[str, Any] | None:
        """Return the stored result for ``key``, or None if never executed."""
        ...

    def put(self, key: str, result: dict[str, Any]) -> None:
        """Persist ``result`` under ``key``; first write wins (never overwrite)."""
        ...


class SqliteIdempotencyStore:
    """SQLite-backed idempotency store (default, ``SCA_CHECKPOINTER=sqlite``)."""

    def __init__(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.execute(_SCHEMA)

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT result FROM idempotency_keys WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        loaded: Any = json.loads(row[0])
        return loaded if isinstance(loaded, dict) else None

    def put(self, key: str, result: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO idempotency_keys (key, result, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(result, default=str), datetime.now(UTC).isoformat()),
            )


class PostgresIdempotencyStore:
    """Postgres-backed idempotency store (``SCA_CHECKPOINTER=postgres``).

    Uses the process-wide shared sync pool from
    :mod:`sca.clients.checkpoint_pool` — no per-operation connect (Phase 6
    pilot blocker fix; v1.0.0 opened a fresh connection per get/put).
    """

    def __init__(self, dsn: str) -> None:
        from sca.clients.checkpoint_pool import get_sync_pool

        self._pool = get_sync_pool(dsn)
        with self._pool.connection() as conn:
            conn.execute(_SCHEMA)

    def get(self, key: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT result FROM idempotency_keys WHERE key = %s", (key,)
            ).fetchone()
        if row is None:
            return None
        # pool connections use dict_row; accept tuple rows too
        raw: Any = row["result"] if isinstance(row, dict) else row[0]
        loaded: Any = json.loads(raw)
        return loaded if isinstance(loaded, dict) else None

    def put(self, key: str, result: dict[str, Any]) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO idempotency_keys (key, result, created_at) VALUES (%s, %s, %s)"
                " ON CONFLICT (key) DO NOTHING",
                (key, json.dumps(result, default=str), datetime.now(UTC).isoformat()),
            )


def get_idempotency_store(settings: Settings) -> IdempotencyStore:
    """Factory: store backend follows ``settings.sca_checkpointer``."""
    if settings.sca_checkpointer == "sqlite":
        return SqliteIdempotencyStore(settings.sca_side_effect_sqlite_path)
    if settings.sca_checkpointer == "postgres":
        if not settings.database_url:
            raise ValueError("SCA_CHECKPOINTER=postgres requires DATABASE_URL to be set")
        return PostgresIdempotencyStore(settings.database_url)
    raise ValueError(f"unknown sca_checkpointer: {settings.sca_checkpointer!r}")


def _perform_side_effect(
    action: dict[str, Any], idempotency_key: str, backend: str
) -> dict[str, Any]:
    """Perform the actual write (mock ERP/OMS call in this phase).

    Deterministic: the external reference is derived from the idempotency
    key, so a replayed key would produce the same reference anyway — the
    store is what guarantees the effect happens exactly once.
    """
    return {
        "ok": True,
        "backend": backend,
        "action_type": action.get("action_type"),
        "reference": f"EXEC-{idempotency_key[:12].upper()}",
        "executed_at": datetime.now(UTC).isoformat(),
    }


def execute_side_effect(
    action: dict[str, Any],
    idempotency_key: str,
    store: IdempotencyStore | None = None,
) -> dict[str, Any]:
    """Execute ``action`` exactly once per ``idempotency_key``.

    On a duplicate key the previously stored result is returned verbatim and
    the side effect is NOT re-executed.
    """
    settings = get_settings()
    store = store if store is not None else get_idempotency_store(settings)
    prior = store.get(idempotency_key)
    if prior is not None:
        return prior
    result = _perform_side_effect(action, idempotency_key, settings.sca_backend)
    store.put(idempotency_key, result)
    return result
