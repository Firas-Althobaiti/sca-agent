"""Integration: real AsyncSqliteSaver via get_checkpointer (Phase 4 Step 0a).

Closes the Phase 3 coverage gap: every other test uses an in-memory saver, this
one exercises the sqlite checkpointer factory end-to-end against a real file,
including durability across two separate saver connections on the same file.
"""

from __future__ import annotations

import operator
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from sca.config import Settings, get_checkpointer


class _S(TypedDict, total=False):
    msgs: Annotated[list[str], operator.add]


async def _node(state: _S) -> dict[str, Any]:
    return {"msgs": ["step"]}


def _trivial_graph() -> Any:
    graph = StateGraph(_S)
    graph.add_node("node", _node)
    graph.add_edge(START, "node")
    graph.add_edge("node", END)
    return graph


async def test_sqlite_checkpointer_persists_across_invocations(tmp_path: Path) -> None:
    db = tmp_path / "checkpoints.db"
    settings = Settings(sca_checkpointer="sqlite", sca_checkpoint_sqlite_path=str(db))

    saver = await get_checkpointer(settings)  # setup() runs inside the factory
    assert isinstance(saver, AsyncSqliteSaver)
    app = _trivial_graph().compile(checkpointer=saver)
    cfg = {"configurable": {"thread_id": "cp-sqlite"}}

    await app.ainvoke({"msgs": []}, cfg)
    result = await app.ainvoke({"msgs": []}, cfg)  # second invocation, same thread_id
    # state accumulated across the two invocations -> checkpoint was persisted
    assert result["msgs"] == ["step", "step"]
    assert db.exists() and db.stat().st_size > 0

    # a SECOND saver over the same file proves on-disk durability (not just
    # the in-memory saver object): the checkpoint is readable back
    saver2 = await get_checkpointer(settings)
    app2 = _trivial_graph().compile(checkpointer=saver2)
    snapshot = await app2.aget_state(cfg)
    assert snapshot.values["msgs"] == ["step", "step"]

    # cleanup: close both aiosqlite connections, then delete the sqlite file
    await saver.conn.close()
    await saver2.conn.close()
    db.unlink()
    assert not db.exists()
