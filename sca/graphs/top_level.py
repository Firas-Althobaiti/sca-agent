"""Top-level graph: ingress -> supervisor -> conditional route -> specialist/responder -> END.

Routing choice (Phase-1 spec asked to choose and document): **conditional edges
with a path map**, not ``Command(goto=...)``. Reason: the safety-stock guardrail
must OVERRIDE the supervisor's own suggestion, so routing cannot be decided by a
value returned from inside the supervisor node; a pure
``route_after_supervisor(state)`` function is deterministic and unit-testable
without executing the graph (C-1).

Note: ``SCAState.messages`` keeps its frozen Phase-0 ``operator.add`` reducer
(blueprint §8.3); stub nodes append plain message dicts. ``add_messages`` is not
the Phase-0 reducer — see HANDOFF.md Phase 1 / Decisions.

Phase 2 wiring: the seven domain subgraphs (``sca/graphs/subgraphs/``) share
``SCAState`` and are added directly as nodes — no wrapper state transformation.
Flow: START -> ingest -> supervisor -> {forced `risk_assessor` leaf |
normalize -> inventory -> supplier -> logistics -> risk -> plan -> responder}.
The Phase 1 `ingress` stub is kept as an exported symbol but the entry node is
now the ingest subgraph, so ``inventory_snapshot`` is
populated before the supervisor's safety-stock check runs.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.config import get_settings
from sca.graphs.subgraphs import (
    build_ingest_subgraph,
    build_inventory_subgraph,
    build_logistics_subgraph,
    build_normalize_subgraph,
    build_plan_subgraph,
    build_risk_subgraph,
    build_supplier_subgraph,
)
from sca.guardrails.rules import check_safety_stock
from sca.schemas.state import SCAState

__all__ = [
    "build_top_level_graph",
    "ingress",
    "inventory_analyst",
    "logistics_planner",
    "responder",
    "risk_assessor",
    "route_after_supervisor",
    "supervisor",
]

NodeUpdate = dict[str, Any]

# Deterministic mock snapshots (split-orient, S-1). Fixture files under
# Settings.sca_fixture_dir land with the backend phase; until then ingress
# fills missing state fields with these.
MOCK_INVENTORY_SNAPSHOT: dict[str, Any] = {
    "columns": ["sku", "on_hand", "daily_demand", "days_of_cover", "at_risk"],
    "index": [0, 1],
    "data": [
        ["SKU-1", 100, 10, 10.0, True],  # under the 21-day safety stock -> forces risk_assessor
        ["SKU-2", 500, 5, 100.0, False],
    ],
}
MOCK_SUPPLIER_DF: dict[str, Any] = {
    "columns": ["supplier", "share"],
    "index": [0],
    "data": [["Acme Supplies", 0.55]],  # above the 0.40 concentration threshold
}
MOCK_FREIGHT_QUOTES: list[dict[str, Any]] = [
    {
        "shipment": "S-1",
        "lane": "Shanghai-LA",
        "origin": "SHA",
        "destination": "LAX",
        "status": "delayed",
        "eta_variance_days": 4.0,
        "fetched_at": "2026-11-23T00:00:00+00:00",
    },
    {
        "shipment": "S-2",
        "lane": "Rotterdam-AMS",
        "origin": "HAM",
        "destination": "AMS",
        "status": "on_time",
        "eta_variance_days": 0.5,
        "fetched_at": "2026-11-23T00:00:00+00:00",
    },
]
MOCK_SIGNALS: list[dict[str, Any]] = [{"kind": "port_congestion", "severity": 0.7}]


async def ingress(state: SCAState) -> NodeUpdate:
    """Mock-backed ingress: fill missing snapshots with deterministic mock data."""
    update: NodeUpdate = {
        "messages": [{"role": "system", "content": "ingress: mock backend snapshots loaded"}],
        "disruption_signals": list(MOCK_SIGNALS),
    }
    if not state.get("thread_id"):
        update["thread_id"] = "mock-run"
    if not state.get("inventory_snapshot"):
        update["inventory_snapshot"] = MOCK_INVENTORY_SNAPSHOT
    if not state.get("supplier_df"):
        update["supplier_df"] = MOCK_SUPPLIER_DF
    if not state.get("freight_quotes"):
        update["freight_quotes"] = MOCK_FREIGHT_QUOTES
    return update


async def supervisor(state: SCAState) -> NodeUpdate:
    """LLM stub (Phase 1): always suggests the fixed next node ``responder``."""
    return {
        "next_node": "responder",
        "messages": [{"role": "assistant", "content": "supervisor(stub): next=responder"}],
    }


def route_after_supervisor(state: SCAState) -> str:
    """Deterministic conditional edge (C-1).

    The safety-stock guardrail OVERRIDES the supervisor stub: any under-stock
    SKU forces ``risk_assessor`` regardless of ``state["next_node"]``.
    """
    settings = get_settings()
    if check_safety_stock(state.get("inventory_snapshot", {}), settings.sca_safety_stock_days):
        return "risk_assessor"
    return state.get("next_node") or "responder"


async def risk_assessor(state: SCAState) -> NodeUpdate:
    """Placeholder specialist node (Phase 1 stub)."""
    return {"messages": [{"role": "assistant", "content": "risk_assessor: stub analysis"}]}


async def inventory_analyst(state: SCAState) -> NodeUpdate:
    """Placeholder specialist node (Phase 1 stub)."""
    return {"messages": [{"role": "assistant", "content": "inventory_analyst: stub analysis"}]}


async def logistics_planner(state: SCAState) -> NodeUpdate:
    """Placeholder specialist node (Phase 1 stub)."""
    return {"messages": [{"role": "assistant", "content": "logistics_planner: stub analysis"}]}


async def responder(state: SCAState) -> NodeUpdate:
    """Stub responder: final user-facing message (Phase 1)."""
    return {"messages": [{"role": "assistant", "content": "responder: summary (stub)"}]}


def build_top_level_graph() -> CompiledStateGraph[SCAState]:
    """Compile the top-level graph (Phase 2 wiring).

    ``START -> ingest -> supervisor`` then the Phase 1 deterministic
    conditional edges: safety-stock violation forces ``risk_assessor`` (leaf);
    otherwise the pipeline ``normalize -> inventory -> supplier -> logistics
    -> risk -> plan -> responder`` runs. All subgraphs share ``SCAState`` and
    are added directly as nodes (no wrapper state transformation).
    """
    graph = StateGraph(SCAState)
    graph.add_node("ingest", build_ingest_subgraph())
    graph.add_node("supervisor", supervisor)
    graph.add_node("normalize", build_normalize_subgraph())
    graph.add_node("inventory", build_inventory_subgraph())
    graph.add_node("supplier", build_supplier_subgraph())
    graph.add_node("logistics", build_logistics_subgraph())
    graph.add_node("risk", build_risk_subgraph())
    graph.add_node("plan", build_plan_subgraph())
    graph.add_node("responder", responder)
    graph.add_node("risk_assessor", risk_assessor)  # Phase 1 forced-route leaf
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "risk_assessor": "risk_assessor",
            "normalize": "normalize",
            "responder": "responder",
        },
    )
    graph.add_edge("normalize", "inventory")
    graph.add_edge("inventory", "supplier")
    graph.add_edge("supplier", "logistics")
    graph.add_edge("logistics", "risk")
    graph.add_edge("risk", "plan")
    graph.add_edge("plan", "responder")
    graph.add_edge("responder", END)
    graph.add_edge("risk_assessor", END)
    return graph.compile()
