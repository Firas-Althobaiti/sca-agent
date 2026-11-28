"""E2E trace-structure tests (CI-1): the routing path must match pinned baselines.

Primary mechanism runs WITHOUT ``LANGSMITH_API_KEY``: a local
``BaseCallbackHandler`` captures ``on_chain_start`` node names. Baselines in
``baselines/route_path.json`` store the SORTED SET of node names (stable
across langgraph minor versions), not the execution sequence.

Secondary: when ``LANGSMITH_API_KEY`` is set, assert the four trace metadata
keys (``thread_id``, ``shipment_id``, ``supplier_id``, ``risk_level``) are
present on the recorded runs; skipped cleanly otherwise. The four keys are
also asserted unconditionally via ``build_invocation_config`` (pure function).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sca.graphs.top_level import build_invocation_config, build_top_level_graph
from sca.schemas.state import SCAState

BASELINES: dict[str, list[str]] = json.loads(
    (Path(__file__).parent / "baselines" / "route_path.json").read_text(encoding="utf-8")
)

TRACE_KEYS = {"thread_id", "shipment_id", "supplier_id", "risk_level"}


class _NodeCollector(BaseCallbackHandler):
    def __init__(self) -> None:
        self.nodes: set[str] = set()
        self.metadata_keys: set[str] = set()

    def on_chain_start(self, serialized: dict[str, Any], inputs: Any, **kwargs: Any) -> None:
        name = kwargs.get("name") or (serialized or {}).get("name")
        if name:
            self.nodes.add(str(name))
        metadata = kwargs.get("metadata")
        if isinstance(metadata, dict):
            self.metadata_keys.update(metadata)


def _snap(rows: list[list[Any]]) -> dict[str, Any]:
    cols = ["sku", "on_hand", "in_transit", "committed", "daily_demand"]
    return {"columns": cols, "index": list(range(len(rows))), "data": rows}


HEALTHY = _snap([["SKU-OK", 1000, 0, 100, 10]])  # days_of_cover 90 >= 21
BREACH = _snap([["SKU-LOW", 10, 0, 5, 10]])  # days_of_cover 0.5 < 21


def _input(snapshot: dict[str, Any], thread: str) -> SCAState:
    return {
        "thread_id": thread,
        "user_context": {"tenant_id": "e2e"},
        "messages": [{"role": "user", "content": "e2e trace probe"}],
        "inventory_snapshot": snapshot,
    }


async def _run(graph: Any, state: SCAState, *, resume: bool) -> _NodeCollector:
    cfg = build_invocation_config(state)
    collector = _NodeCollector()
    cfg["callbacks"] = [collector]
    result = await graph.ainvoke(state, cfg)
    if resume and "__interrupt__" in result:
        await graph.ainvoke(Command(resume={"status": "approved"}), cfg)
    return collector


async def test_normal_pipeline_matches_baseline() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    collector = await _run(graph, _input(HEALTHY, "e2e-normal"), resume=False)
    assert sorted(collector.nodes) == BASELINES["normal_pipeline"]
    assert TRACE_KEYS <= collector.metadata_keys


async def test_safety_stock_breach_forced_path_matches_baseline() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    collector = await _run(graph, _input(BREACH, "e2e-breach"), resume=False)
    assert sorted(collector.nodes) == BASELINES["safety_stock_breach_forced_path"]
    assert TRACE_KEYS <= collector.metadata_keys


async def test_hitl_interrupt_resume_matches_baseline() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    collector = await _run(graph, _input(BREACH, "e2e-hitl"), resume=True)
    assert sorted(collector.nodes) == BASELINES["hitl_interrupt_resume"]
    assert TRACE_KEYS <= collector.metadata_keys


def test_invocation_config_carries_four_trace_keys() -> None:
    cfg = build_invocation_config(_input(HEALTHY, "e2e-meta"))
    metadata = cfg["metadata"]
    assert TRACE_KEYS <= set(metadata)
    assert metadata["thread_id"] == "e2e-meta"
    assert metadata["shipment_id"] is None
    assert metadata["supplier_id"] is None
    assert metadata["risk_level"] is None


@pytest.mark.skipif(
    os.getenv("LANGSMITH_API_KEY") is None,
    reason="LANGSMITH_API_KEY not set — metadata keys asserted via callback instead",
)
async def test_langsmith_metadata_present_when_tracing() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    collector = await _run(graph, _input(HEALTHY, "e2e-langsmith"), resume=False)
    assert TRACE_KEYS <= collector.metadata_keys
