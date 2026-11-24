"""C-1 routing assertions (Phase 3, Flag 3 fix).

A safety-stock breach no longer ends at a ``risk_assessor`` leaf: it forces
``risk_level="critical"`` and runs the FULL pipeline through ``plan``, so
``pending_actions`` is non-empty at graph exit and ``plan`` runs before
``responder`` in the node sequence.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sca.graphs.top_level import build_top_level_graph, route_after_supervisor
from sca.schemas.state import SCAState

UNDER_STOCK: dict[str, Any] = {
    "columns": ["sku", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-X", 5.0, True]],  # 5 < 21 default safety stock
}
COMPLIANT: dict[str, Any] = {
    "columns": ["sku", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-Y", 100.0, False]],
}

EXPECTED_NODES = {
    "ingest",
    "supervisor",
    "safety_stock_escalation",
    "normalize",
    "inventory",
    "supplier",
    "logistics",
    "risk",
    "plan",
    "hitl_gate",
    "execute",
    "responder",
}


def test_under_safety_stock_overrides_supervisor_stub() -> None:
    # C-1: supervisor stub returns next_node="responder", but the safety-stock
    # guardrail must force the escalation + full pipeline regardless.
    state: SCAState = {"inventory_snapshot": UNDER_STOCK, "next_node": "responder"}
    assert route_after_supervisor(state) == "escalate"


def test_compliant_inventory_follows_supervisor_stub() -> None:
    state: SCAState = {"inventory_snapshot": COMPLIANT, "next_node": "responder"}
    assert route_after_supervisor(state) == "responder"


def test_pipeline_route_honored_when_supervisor_suggests_it() -> None:
    state: SCAState = {"inventory_snapshot": COMPLIANT, "next_node": "normalize"}
    assert route_after_supervisor(state) == "normalize"


def test_default_next_node_when_missing() -> None:
    assert route_after_supervisor({"inventory_snapshot": COMPLIANT}) == "responder"


def test_risk_assessor_removed_from_compiled_graph() -> None:
    # Flag 3: the risk_assessor leaf no longer exists anywhere in the graph.
    graph = build_top_level_graph()
    assert "risk_assessor" not in graph.nodes
    assert EXPECTED_NODES <= set(graph.nodes)


async def _node_sequence(graph: Any, inp: Any, cfg: dict[str, Any]) -> list[str]:
    seq: list[str] = []
    async for chunk in graph.astream(inp, cfg, stream_mode="updates"):
        for key in chunk:
            if key != "__interrupt__":
                seq.append(str(key))
    return seq


async def test_safety_stock_breach_produces_pending_action_and_plan_before_responder() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t-forced"}}
    inp = {"thread_id": "t-forced", "inventory_snapshot": UNDER_STOCK, "next_node": "responder"}

    seq = await _node_sequence(graph, inp, cfg)
    assert "safety_stock_escalation" in seq
    assert "plan" in seq  # full pipeline runs on the forced path (not a leaf)

    paused = await graph.aget_state(cfg)
    values = paused.values
    # pre-requisite assertion: non-empty pending_actions at graph exit (paused
    # at the HITL gate), with risk_level forced to critical
    assert values.get("pending_actions"), "safety-stock breach must produce a pending action"
    assert values.get("risk_level") == "critical"
    assert values.get("approval_status") == "pending"

    # resume with approval -> hitl_gate -> execute -> responder
    seq2 = await _node_sequence(graph, Command(resume={"status": "approved"}), cfg)
    full = seq + seq2
    assert "plan" in full and "responder" in full
    assert full.index("plan") < full.index("responder")  # plan before responder
    assert "hitl_gate" in seq2 and "execute" in seq2

    final = await graph.aget_state(cfg)
    executed = final.values.get("executed_actions") or []
    assert executed and executed[-1]["status"] == "executed"


async def test_responder_path_without_breach() -> None:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t-ok"}}
    result = await graph.ainvoke({"thread_id": "t-ok", "inventory_snapshot": COMPLIANT}, cfg)
    contents = [str(m.get("content")) for m in result["messages"]]
    assert any(c.startswith("responder:") for c in contents)
    assert not result.get("pending_actions")
    assert "__interrupt__" not in result
