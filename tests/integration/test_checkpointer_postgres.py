"""Integration: real AsyncPostgresSaver via get_checkpointer (Phase 4 Step 0a).

Skipped locally (no DATABASE_URL); runs in the CI `test` job, which provisions a
Postgres 16 service container and sets DATABASE_URL + SCA_CHECKPOINTER=postgres.
"""

from __future__ import annotations

import operator
import os
from typing import Annotated, Any, TypedDict

import pytest
from langgraph.graph import END, START, StateGraph

from sca.config import Settings, get_checkpointer

pytestmark = pytest.mark.skipif(
    os.getenv("DATABASE_URL") is None,
    reason="Postgres not configured (DATABASE_URL unset) — CI test job provides it",
)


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


async def test_postgres_checkpointer_persists_across_invocations() -> None:
    import psycopg
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    dsn = os.environ["DATABASE_URL"]
    settings = Settings(sca_checkpointer="postgres", database_url=dsn)

    saver = await get_checkpointer(settings)  # dict_row + setup() inside the factory
    assert isinstance(saver, AsyncPostgresSaver)
    app = _trivial_graph().compile(checkpointer=saver)
    cfg = {"configurable": {"thread_id": "cp-postgres"}}

    await app.ainvoke({"msgs": []}, cfg)
    result = await app.ainvoke({"msgs": []}, cfg)
    assert result["msgs"] == ["step", "step"]

    # second saver over the same database proves durability in Postgres
    saver2 = await get_checkpointer(settings)
    app2 = _trivial_graph().compile(checkpointer=saver2)
    snapshot = await app2.aget_state(cfg)
    assert snapshot.values["msgs"] == ["step", "step"]

    # cleanup: truncate the checkpointer tables so reruns start clean
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
            await conn.execute(f"TRUNCATE TABLE {table}")  # fixed table names, not user input
    await saver.conn.close()
    await saver2.conn.close()
