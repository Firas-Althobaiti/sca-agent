"""Integration: graceful shutdown durability for HITL-paused runs (M-1, Phase 5 Step 3).

A graph invocation pauses at ``hitl_gate`` (``plan`` proposed
``switch_supplier``). The worker then receives SIGTERM: its saver connection
is closed, and a NEW saver (new "process") is opened on the SAME sqlite file.
Resuming with ``Command(resume={"status": "approved"})`` against the new
saver must complete the run, append exactly one ``executed`` audit entry,
and reuse the pre-shutdown idempotency key — no Postgres, no Docker, no
Kubernetes required (``AsyncSqliteSaver`` on a temp file).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import aiosqlite
import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from sca.config import get_settings
from sca.graphs.top_level import build_top_level_graph
from sca.nodes.execute import compute_idempotency_key

UNDER_STOCK: dict[str, Any] = {
    "columns": ["sku", "on_hand", "daily_demand", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-X", 10, 10, 1.0, True]],  # 1 < 21 default safety stock
}
CONCENTRATED: dict[str, Any] = {
    "columns": ["supplier", "share"],
    "index": [0],
    "data": [["Acme Supplies", 0.55]],  # > 0.40 -> plan proposes switch_supplier
}


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetic settings: sqlite checkpointer + temp idempotency store.

    Follows the AGENTS.md CI-isolation pattern: the CI `test` job exports
    SCA_CHECKPOINTER=postgres + DATABASE_URL, so force the sqlite defaults
    explicitly and clear the settings cache on the way in and out.
    """
    monkeypatch.setenv("SCA_CHECKPOINTER", "sqlite")
    monkeypatch.setenv("SCA_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setenv("SCA_SIDE_EFFECT_SQLITE_PATH", str(tmp_path / "side_effects.db"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


async def test_hitl_pause_survives_saver_close_and_resumes_with_same_idempotency_key(
    isolated_env: Path,
) -> None:
    db = isolated_env / "checkpoints.db"
    thread_id = "t-sigterm"
    cfg = {"configurable": {"thread_id": thread_id}}
    inp: dict[str, Any] = {
        "thread_id": thread_id,
        "inventory_snapshot": UNDER_STOCK,
        "supplier_df": CONCENTRATED,
    }
    try:
        # --- Phase 1: run until the HITL gate pauses ---
        conn1 = await aiosqlite.connect(db)
        saver1 = AsyncSqliteSaver(conn1)
        await saver1.setup()
        graph1 = build_top_level_graph(checkpointer=saver1)

        r1 = await graph1.ainvoke(inp, cfg)
        assert "__interrupt__" in r1, "plan's switch_supplier proposal must pause at hitl_gate"
        paused = await graph1.aget_state(cfg)
        assert paused.next == ("hitl_gate",)
        action = r1["pending_actions"][-1]
        assert action["action_type"] == "switch_supplier"
        pre_shutdown_key = compute_idempotency_key(thread_id, action)

        # --- Simulate SIGTERM: the worker closes its saver connection ---
        await saver1.conn.close()

        # --- Phase 2: a NEW saver ("process") opens the same file and resumes ---
        conn2 = await aiosqlite.connect(db)
        saver2 = AsyncSqliteSaver(conn2)
        await saver2.setup()
        graph2 = build_top_level_graph(checkpointer=saver2)

        r2 = await graph2.ainvoke(Command(resume={"status": "approved"}), cfg)
        assert "__interrupt__" not in r2, "resumed run must complete after shutdown"

        executed = r2.get("executed_actions") or []
        assert len(executed) == 1, "exactly one executed entry after resume"
        assert executed[0]["status"] == "executed"
        assert (
            executed[0]["idempotency_key"] == pre_shutdown_key
        ), "post-shutdown execution must reuse the pre-shutdown idempotency key"
        assert r2.get("approval_status") == "approved"

        await saver2.conn.close()
    finally:
        if db.exists():
            db.unlink()
        assert not db.exists()
