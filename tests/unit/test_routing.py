"""C-1 routing assertion: guardrail override beats the supervisor stub."""

from __future__ import annotations

from typing import Any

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


def test_under_safety_stock_overrides_supervisor_stub() -> None:
    # C-1: supervisor stub returns next_node="responder", but the safety-stock
    # guardrail must force "risk_assessor" regardless.
    state: SCAState = {"inventory_snapshot": UNDER_STOCK, "next_node": "responder"}
    assert route_after_supervisor(state) == "risk_assessor"


def test_compliant_inventory_follows_supervisor_stub() -> None:
    state: SCAState = {"inventory_snapshot": COMPLIANT, "next_node": "responder"}
    assert route_after_supervisor(state) == "responder"


def test_default_next_node_when_missing() -> None:
    assert route_after_supervisor({"inventory_snapshot": COMPLIANT}) == "responder"


async def test_graph_end_to_end_forces_risk_assessor() -> None:
    graph = build_top_level_graph()
    result = await graph.ainvoke(
        {"thread_id": "t-override", "inventory_snapshot": UNDER_STOCK, "next_node": "responder"}
    )
    contents = [str(m.get("content")) for m in result["messages"]]
    assert any("risk_assessor" in c for c in contents)
    assert not any(c.startswith("responder:") for c in contents)


async def test_graph_end_to_end_responder_path() -> None:
    graph = build_top_level_graph()
    result = await graph.ainvoke({"thread_id": "t-ok", "inventory_snapshot": COMPLIANT})
    contents = [str(m.get("content")) for m in result["messages"]]
    assert any(c.startswith("responder:") for c in contents)
    assert not any("risk_assessor" in c for c in contents)
