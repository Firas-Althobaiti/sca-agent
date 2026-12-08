"""Process-wide connection pools for Postgres (checkpointer + idempotency store).

Phase 6 pilot blocker fix: v1.0.0 opened a NEW psycopg connection per
idempotency operation and held a single raw connection for the checkpointer
with no recovery — after a DB restart every read failed (probe D: reading a
closed sqlite saver raises ``ValueError: no active connection`` and there is no
reconnect).

Now:

- :func:`get_pool` — shared ``AsyncConnectionPool`` (min_size=2, max_size=10)
  backing ``AsyncPostgresSaver``. psycopg_pool re-opens broken connections on
  checkout, and :func:`get_pool` rebuilds a closed pool, so a DB restart is
  survived without a process restart.
- :func:`get_sync_pool` — shared sync ``ConnectionPool`` backing
  ``PostgresIdempotencyStore``. The store API is sync (called from
  ``execute_node`` via the sync ``execute_side_effect``), and one psycopg pool
  object cannot be both sync and async — so each direction gets one shared
  pool keyed by DSN. Still no per-op connect.
- :func:`run_with_retry` — exponential-backoff retry on
  ``psycopg.OperationalError`` (3 tries, 100ms doubling to 2s), used by the
  ``/health`` DB probe and saver setup.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, ConnectionPool

__all__ = ["close_all_pools", "get_pool", "get_sync_pool", "run_with_retry"]

T = TypeVar("T")

# Async pools are bound to the event loop they were opened on, so they are
# keyed by (dsn, loop): production has one loop -> one pool; tests (one loop
# per test) get a fresh pool per loop instead of "Event loop is closed".
_async_pools: dict[tuple[str, asyncio.AbstractEventLoop], AsyncConnectionPool[Any]] = {}
_sync_pools: dict[str, ConnectionPool[Any]] = {}

# autocommit + dict rows: the LangGraph saver expects named-row access.
_POOL_KWARGS: dict[str, Any] = {"autocommit": True, "row_factory": dict_row}


async def get_pool(dsn: str) -> AsyncConnectionPool[Any]:
    """Return the shared async pool for ``dsn`` on the CURRENT event loop."""
    loop = asyncio.get_running_loop()
    # purge pools belonging to dead loops
    for key in [k for k, p in _async_pools.items() if k[1].is_closed()]:
        _async_pools.pop(key, None)
    key = (dsn, loop)
    pool: AsyncConnectionPool[Any] | None = _async_pools.get(key)
    if pool is None or pool.closed:
        pool = AsyncConnectionPool(
            conninfo=dsn, min_size=2, max_size=10, open=False, kwargs=_POOL_KWARGS
        )
        await pool.open(wait=True)
        _async_pools[key] = pool
    return pool


def get_sync_pool(dsn: str) -> ConnectionPool[Any]:
    """Return the shared sync pool for ``dsn`` (idempotency store)."""
    pool: ConnectionPool[Any] | None = _sync_pools.get(dsn)
    if pool is None or pool.closed:
        pool = ConnectionPool(conninfo=dsn, min_size=1, max_size=4, open=True, kwargs=_POOL_KWARGS)
        _sync_pools[dsn] = pool
    return pool


async def run_with_retry(
    op: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.1,
    max_delay: float = 2.0,
) -> T:
    """Await ``op()``, retrying ``psycopg.OperationalError`` with backoff.

    3 tries by default: 100ms, 200ms, 400ms (capped at ``max_delay``=2s), then
    the last error is re-raised.
    """
    import psycopg

    delay = base_delay
    for attempt in range(1, attempts + 1):
        try:
            return await op()
        except psycopg.OperationalError:
            if attempt == attempts:
                raise
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, max_delay)
    raise AssertionError("unreachable")  # pragma: no cover


async def close_all_pools() -> None:
    """Close every pool (used by tests and graceful shutdown)."""
    for apool in _async_pools.values():
        await apool.close()
    for spool in _sync_pools.values():
        spool.close()
    _async_pools.clear()
    _sync_pools.clear()
