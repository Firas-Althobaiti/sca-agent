"""Integration: checkpointer survives connection loss (Phase 6 pilot blocker).

v1.0.0 held a single raw connection (checkpointer) and a per-op connect
(idempotency store) — after a DB restart nothing recovered (probe D).

- sqlite: pause a HITL thread, close the saver's connection (simulated crash),
  assert the health probe now fails, then open a NEW saver on the same file
  and resume — works without a process restart.
- sqlite (fresh file): unlink + recreate -> the new saver starts clean.
- postgres (DATABASE_URL set, e.g. the CI test job): pause, close the shared
  pool, build a fresh saver through get_checkpointer (pool re-created), resume.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from langgraph.types import Command

from sca.clients.checkpoint_pool import close_all_pools, get_pool
from sca.config import Settings, get_checkpointer, probe_checkpointer
from sca.graphs.top_level import build_top_level_graph

UNDER_STOCK: dict[str, Any] = {
    "columns": ["sku", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-X", 5.0, True]],
}
CONCENTRATED: dict[str, Any] = {
    "columns": ["supplier", "country", "share"],
    "index": [0],
    "data": [["ACME SUPPLIES", "US", 0.55]],
}


def _seed(thread_id: str) -> dict[str, Any]:
    return {
        "thread_id": thread_id,
        "inventory_snapshot": UNDER_STOCK,
        "supplier_df": CONCENTRATED,
        "user_context": {"tenant_id": "acme"},
        "next_node": "responder",
    }


async def _pause(graph: Any, thread_id: str) -> dict[str, Any]:
    result = await graph.ainvoke(_seed(thread_id), {"configurable": {"thread_id": thread_id}})
    assert "__interrupt__" in result
    assert result["pending_actions"]
    return result


async def _resume(graph: Any, thread_id: str) -> dict[str, Any]:
    return await graph.ainvoke(
        Command(resume={"status": "approved"}), {"configurable": {"thread_id": thread_id}}
    )


async def test_sqlite_reconnect_same_file(tmp_path: Path) -> None:
    settings = Settings(
        sca_checkpointer="sqlite", sca_checkpoint_sqlite_path=str(tmp_path / "c.db")
    )
    saver = await get_checkpointer(settings)
    graph = build_top_level_graph(checkpointer=saver)
    await _pause(graph, "recon-sqlite")
    await probe_checkpointer(settings, saver)  # db up before the "crash"

    await saver.conn.close()  # simulate crash / DB restart
    with pytest.raises((ValueError, RuntimeError)):
        await probe_checkpointer(settings, saver)  # probe reports down

    # reopen: brand-new saver on the same file, no process restart
    saver2 = await get_checkpointer(settings)
    graph2 = build_top_level_graph(checkpointer=saver2)
    resumed = await _resume(graph2, "recon-sqlite")
    executed = [r for r in resumed["executed_actions"] if r["status"] == "executed"]
    assert len(executed) == 1
    assert executed[0]["idempotency_key"]  # idempotency preserved across restart
    await probe_checkpointer(settings, saver2)  # db up again


async def test_sqlite_fresh_file_starts_clean(tmp_path: Path) -> None:
    path = tmp_path / "fresh.db"
    settings = Settings(sca_checkpointer="sqlite", sca_checkpoint_sqlite_path=str(path))
    saver = await get_checkpointer(settings)
    await saver.conn.close()
    path.unlink()  # file lost -> recreate
    saver2 = await get_checkpointer(settings)
    tup = await saver2.aget_tuple({"configurable": {"thread_id": "never-seen"}})
    assert tup is None  # clean slate, no stale state
    await probe_checkpointer(settings, saver2)


@pytest.mark.skipif(
    os.getenv("DATABASE_URL") is None,
    reason="Postgres not configured (DATABASE_URL unset) — CI test job provides it",
)
async def test_postgres_pool_reconnect() -> None:
    dsn = os.environ["DATABASE_URL"]
    settings = Settings(sca_checkpointer="postgres", database_url=dsn)
    saver = await get_checkpointer(settings)
    graph = build_top_level_graph(checkpointer=saver)
    await _pause(graph, "recon-pg")
    await probe_checkpointer(settings, saver)  # up

    pool = await get_pool(dsn)
    await pool.close()  # simulate DB restart: whole pool dies
    # get_pool rebuilds a closed pool on next use -> the probe RECONNECTS
    # without a process restart (this is the fix; v1.0.0 raised here)
    await probe_checkpointer(settings, saver)  # must NOT raise
    await close_all_pools()
    saver2 = await get_checkpointer(settings)  # pool re-created on demand
    graph2 = build_top_level_graph(checkpointer=saver2)
    resumed = await _resume(graph2, "recon-pg")
    executed = [r for r in resumed["executed_actions"] if r["status"] == "executed"]
    assert len(executed) == 1
    await probe_checkpointer(settings, saver2)  # up again
    await close_all_pools()
