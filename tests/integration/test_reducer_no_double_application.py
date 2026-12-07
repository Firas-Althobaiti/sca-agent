"""Regression: reducer double-application across former subgraph boundaries.

v1.0.0 compiled each stage as a single-node StateGraph sharing ``SCAState``;
every parent->subgraph boundary re-applied the ``operator.add`` reducers, so
one unseeded run produced 288 disruption_signals (fixtures have 3) and 383
messages. Phase 6 registers plain node functions, so each channel is written
exactly once per node. These tests fail on v1.0.0 and must pass now.
"""

from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sca.config import get_settings
from sca.graphs.top_level import build_top_level_graph

_UNSEEDED: dict[str, Any] = {
    "messages": [{"role": "user", "content": "full check"}],
    "user_context": {},
}


async def test_unseeded_pipeline_does_not_multiply_reducer_channels() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "reducer-check-unseeded"}}

    paused = await graph.ainvoke(_UNSEEDED, cfg)
    # fixtures carry exactly 3 risk signals; v1.0.0 multiplied them to 288
    assert len(paused.get("disruption_signals", [])) == 3
    # fixture inventory has under-stock SKUs -> forced escalation path pins
    # risk_level=critical (safety_stock_escalation); the signal-derived score
    # alone (1.7) would be "high" — covered by the safe-path test below.
    assert paused.get("risk_level") == "critical"
    assert len(paused.get("pending_actions", [])) == 1
    # 1 user message + one message per graph node (no 383-message blow-up)
    assert len(paused.get("messages", [])) <= 12

    resumed = await graph.ainvoke(Command(resume={"status": "approved"}), cfg)
    assert len(resumed.get("executed_actions", [])) == 1
    assert len(resumed.get("pending_actions", [])) == 1  # historical proposal kept


async def test_unseeded_safe_path_risk_level_not_inflated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # safety-stock threshold 0 -> no breach -> safe path; 3 fixture signals
    # score 1.7 -> risk_level "high" (v1.0.0 inflated this to "critical").
    monkeypatch.setenv("SCA_SAFETY_STOCK_DAYS", "0")
    get_settings.cache_clear()
    try:
        graph = build_top_level_graph(checkpointer=MemorySaver())
        cfg = {"configurable": {"thread_id": "reducer-check-safe"}}
        result = await graph.ainvoke(_UNSEEDED, cfg)
        assert len(result.get("disruption_signals", [])) == 3
        assert result.get("risk_level") == "high"
        assert len(result.get("pending_actions", [])) <= 1
    finally:
        get_settings.cache_clear()
