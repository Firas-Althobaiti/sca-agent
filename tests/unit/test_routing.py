"""C-1 routing assertions (Phase 5 Step 0a supervisor fix).

The supervisor stub now routes the SAFE path into the pipeline at
``normalize`` (instead of short-circuiting to ``responder``), so ``plan``
runs before ``responder`` on every path:

- safe input (no safety-stock breach, empty pending actions): the full
  pipeline runs, ``plan`` proposes nothing, ``hitl_gate`` passes through with
  ``approval_status="approved"`` — no HITL pause;
- at-risk input (safety-stock breach): the deterministic override still
  forces ``safety_stock_escalation`` (``risk_level="critical"``) into the
  full pipeline, ``plan`` proposes, and the graph PAUSES at ``hitl_gate``.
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
    # C-1: supervisor stub returns next_node="normalize", but the safety-stock
    # guardrail must force the escalation + full pipeline regardless.
    state: SCAState = {"inventory_snapshot": UNDER_STOCK, "next_node": "normalize"}
    assert route_after_supervisor(state) == "escalate"


def test_safe_inventory_follows_supervisor_into_pipeline() -> None:
    # Phase 5: safe path entry is the pipeline (normalize), not responder.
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


async def test_safe_input_runs_plan_before_responder_without_hitl_pause() -> None:
    # Phase 5 required behavior: safe input -> sequence contains plan before
    # responder, and pauses_at_hitl=False (hitl_gate passes through).
    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t-safe"}}
    inp = {"thread_id": "t-safe", "inventory_snapshot": COMPLIANT, "next_node": "normalize"}

    seq = await _node_sequence(graph, inp, cfg)
    assert "plan" in seq and "responder" in seq
    assert seq.index("plan") < seq.index("responder")  # plan before responder

    snapshot = await graph.aget_state(cfg)
    pauses_at_hitl = bool(snapshot.next)
    assert pauses_at_hitl is False, "safe input must not pause at hitl_gate"
    values = snapshot.values
    assert not values.get("pending_actions"), "safe input: plan proposes nothing"
    assert values.get("approval_status") == "approved"  # hitl_gate pass-through
    contents = [str(m.get("content")) for m in values["messages"]]
    assert any(c.startswith("responder:") for c in contents)


async def test_safety_stock_breach_escalates_and_pauses_at_hitl() -> None:
    # Phase 5 required behavior: at-risk input -> sequence contains
    # safety_stock_escalation, and pauses_at_hitl=True.
    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t-forced"}}
    inp = {"thread_id": "t-forced", "inventory_snapshot": UNDER_STOCK, "next_node": "normalize"}

    seq = await _node_sequence(graph, inp, cfg)
    assert "safety_stock_escalation" in seq
    assert "plan" in seq  # full pipeline runs on the forced path (not a leaf)

    paused = await graph.aget_state(cfg)
    assert bool(paused.next), "safety-stock breach must pause at hitl_gate"
    values = paused.values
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
