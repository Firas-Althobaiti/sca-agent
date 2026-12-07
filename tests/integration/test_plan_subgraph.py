"""Integration: plan subgraph proposes (SI-1) with the six required keys."""

from __future__ import annotations

import inspect

from sca.graphs.subgraphs import (
    ingest_node,
    plan,
    plan_node,
    risk_node,
)
from sca.schemas.state import SCAState

REQUIRED_KEYS = {
    "action_type",
    "reason",
    "impact_scope",
    "confidence",
    "evidence_refs",
    "required_role",
}


async def test_plan_appends_six_key_proposal() -> None:
    inp: dict = {"thread_id": "it-plan", "user_context": {"tenant_id": "acme"}}
    state = {**inp, **await ingest_node(inp)}
    state = {**state, **await risk_node(state)}
    result = await plan_node(state)
    proposal = result["pending_actions"][-1]  # Phase 1 decision B: latest proposal
    assert set(proposal) == REQUIRED_KEYS
    assert proposal["action_type"] in {
        "switch_supplier",
        "create_purchase_order",
        "adjust_safety_stock",
    }
    # fixture has a >40% supplier (Acme 0.55) -> switch_supplier wins
    assert proposal["action_type"] == "switch_supplier"


async def test_plan_no_action_warranted() -> None:
    state: SCAState = {
        "risk_level": "low",
        "disruption_signals": [],
        "inventory_snapshot": {
            "columns": ["sku", "on_hand", "in_transit", "committed", "daily_demand"],
            "index": [0],
            "data": [["SKU-OK", 1000, 0, 0, 1]],
        },
        "supplier_df": {
            "columns": ["supplier", "share"],
            "index": [0],
            "data": [["SMALL SUPPLIER", 0.1]],
        },
    }
    result = await plan_node(state)
    assert result.get("pending_actions", []) == []
    assert any("no action" in str(m.get("content")).lower() for m in result["messages"])


def test_plan_module_references_no_side_effect_tool() -> None:
    # SI-1: plan only proposes; no side-effect tool may be referenced here.
    assert "execute_side_effect" not in inspect.getsource(plan)
