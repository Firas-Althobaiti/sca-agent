"""Top-level graph: ingress -> supervisor -> conditional route -> pipeline -> HITL -> responder.

Routing choice (Phase-1 spec asked to choose and document): **conditional edges
with a path map**, not ``Command(goto=...)``. Reason: the safety-stock guardrail
must OVERRIDE the supervisor's own suggestion, so routing cannot be decided by a
value returned from inside the supervisor node; a pure
``route_after_supervisor(state)`` function is deterministic and unit-testable
without executing the graph (C-1).

Note: ``SCAState.messages`` keeps its frozen Phase-0 ``operator.add`` reducer
(blueprint §8.3); stub nodes append plain message dicts. ``add_messages`` is not
the Phase-0 reducer — see HANDOFF.md Phase 1 / Decisions.

Phase 2 wiring: the seven domain nodes (``sca/graphs/subgraphs/``) share
``SCAState`` and are added directly as plain node functions — Phase 6 removed
the compiled subgraph wrappers (each boundary re-applied the S-2
``operator.add`` reducers and multiplied append-only channels).

Phase 3 routing (Flag 3 fix): the old forced-route risk leaf is DELETED. When
``check_safety_stock`` is True the graph now runs the FULL
pipeline ``normalize -> inventory -> supplier -> logistics -> risk -> plan``
with ``risk_level="critical"`` forced in state (only if not already set) by
the ``safety_stock_escalation`` node, so ``plan`` appends a proposal to
``pending_actions`` on the path that most needs one. Flow:

``START -> ingest -> supervisor -> {safety_stock_escalation -> normalize |
normalize} -> inventory -> supplier -> logistics -> risk -> plan
-> hitl_gate -> {execute | responder} -> responder -> END``.

Phase 5 (Step 0a, routing fix): the supervisor stub no longer short-circuits
to ``responder`` — the safe path also enters the pipeline at ``normalize``,
so ``plan`` runs on every path (closes ``routing_accuracy=0.000``). On a
safe input ``plan`` proposes nothing (no breach / concentration / risk) and
``hitl_gate`` passes through with ``approval_status="approved"``.

``hitl_gate`` interrupts (HITL) when the pending action requires human
approval; on resume, ``approved``/``edited``/``rejected`` route to ``execute``
(which records the outcome in ``executed_actions`` — rejections never touch
the side-effect tool, SI-1) and then to ``responder``.

The Phase 1 `ingress` stub is kept as an exported symbol but the entry node is
the ingest subgraph, so ``inventory_snapshot`` is populated before the
supervisor's safety-stock check runs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.config import get_settings
from sca.graphs.subgraphs import (
    ingest_node,
    inventory_node,
    logistics_node,
    normalize_node,
    plan_node,
    risk_node,
    supplier_node,
)
from sca.guardrails.rules import check_safety_stock
from sca.nodes.execute import execute_node
from sca.nodes.hitl_gate import hitl_gate_node
from sca.schemas.state import SCAState

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

__all__ = [
    "build_invocation_config",
    "build_top_level_graph",
    "ingress",
    "inventory_analyst",
    "logistics_planner",
    "responder",
    "route_after_hitl",
    "route_after_supervisor",
    "safety_stock_escalation",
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
        ["SKU-1", 100, 10, 10.0, True],  # under the 21-day safety stock -> forces the full pipeline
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
    """LLM stub: routes the safe path into the pipeline at ``normalize``.

    Phase 5 Step 0a: the fixed ``responder`` return is replaced — the safe
    path now runs ``normalize -> ... -> plan -> hitl_gate`` so ``plan``
    executes on every path (closes ``routing_accuracy=0.000``). The
    deterministic safety-stock override in :func:`route_after_supervisor`
    still forces ``safety_stock_escalation`` on breach inputs regardless of
    this suggestion.
    """
    return {
        "next_node": "normalize",
        "messages": [{"role": "assistant", "content": "supervisor(stub): next=normalize"}],
    }


async def safety_stock_escalation(state: SCAState) -> NodeUpdate:
    """Flag-3 replacement for the deleted forced-route risk leaf.

    Sets ``risk_level="critical"`` (only if not already set) so the forced
    safety-stock-breach path flows through the full pipeline and ``plan``
    proposes an action, instead of ending at a leaf that produced none.
    """
    update: NodeUpdate = {
        "messages": [
            {
                "role": "assistant",
                "content": "safety_stock_escalation: breach confirmed; risk_level=critical, "
                "running full pipeline through plan",
            }
        ]
    }
    if state.get("risk_level") is None:
        update["risk_level"] = "critical"
    return update


def route_after_supervisor(state: SCAState) -> str:
    """Deterministic conditional edge (C-1).

    The safety-stock guardrail OVERRIDES the supervisor stub: any under-stock
    SKU forces the escalation + full pipeline (``escalate`` -> ``normalize``
    -> ... -> ``plan``) regardless of ``state["next_node"]``; otherwise the
    supervisor's suggestion (stub: ``normalize``, the safe-path entry) is
    followed.
    """
    settings = get_settings()
    if check_safety_stock(state.get("inventory_snapshot", {}), settings.sca_safety_stock_days):
        return "escalate"
    return state.get("next_node") or "responder"


async def inventory_analyst(state: SCAState) -> NodeUpdate:
    """Placeholder specialist node (Phase 1 stub)."""
    return {"messages": [{"role": "assistant", "content": "inventory_analyst: stub analysis"}]}


async def logistics_planner(state: SCAState) -> NodeUpdate:
    """Placeholder specialist node (Phase 1 stub)."""
    return {"messages": [{"role": "assistant", "content": "logistics_planner: stub analysis"}]}


def route_after_hitl(state: SCAState) -> str:
    """Deterministic conditional edge after ``hitl_gate`` (Phase 3).

    Any recorded HITL decision (``approved``/``edited``/``rejected``) routes to
    ``execute``, which performs the side effect on approval or records the
    rejection — both append to ``executed_actions`` (audit) — and then flows
    to ``responder``. Anything else (no decision) goes straight to responder.
    """
    if state.get("approval_status") in {"approved", "edited", "rejected"}:
        return "execute"
    return "responder"


async def responder(state: SCAState) -> NodeUpdate:
    """Stub responder: final user-facing message (Phase 1)."""
    return {"messages": [{"role": "assistant", "content": "responder: summary (stub)"}]}


def build_invocation_config(
    state: SCAState,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the RunnableConfig for one invocation of the top-level graph (Phase 4).

    ``metadata`` always carries the four trace keys — ``thread_id``,
    ``shipment_id``, ``supplier_id``, ``risk_level`` — computed from ``state``;
    missing keys become None (never crash). ``extra_metadata`` (e.g. the
    graph's ``default_metadata``) is merged on top. LangSmith picks these up
    when ``LANGCHAIN_TRACING_V2=true``; the callback-based recorder in
    ``tests/e2e`` reads them regardless.
    """
    thread_id = state.get("thread_id") or "unknown-thread"
    metadata: dict[str, Any] = {
        "thread_id": thread_id,
        "shipment_id": state.get("shipment_id"),
        "supplier_id": state.get("user_context", {}).get("supplier_id"),
        "risk_level": state.get("risk_level"),
    }
    if extra_metadata:
        metadata.update(extra_metadata)
    return {"configurable": {"thread_id": thread_id}, "metadata": metadata}


def build_top_level_graph(
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> CompiledStateGraph[SCAState]:
    """Compile the top-level graph (Phase 3 wiring, Phase 4 tracing metadata).

    ``START -> ingest -> supervisor`` then the deterministic conditional edges:
    a safety-stock violation forces ``safety_stock_escalation`` (sets
    ``risk_level="critical"``) which continues into the pipeline
    ``normalize -> inventory -> supplier -> logistics -> risk -> plan``;
    otherwise the supervisor's ``next_node`` is followed (stub since Phase 5:
    ``normalize``, so the safe path also runs the full pipeline through
    ``plan``). ``plan -> hitl_gate``; from ``hitl_gate`` a recorded decision
    routes to ``execute`` (SI-1 side effects / rejection audit) and then
    ``responder``.
    All domain nodes share ``SCAState`` and are registered as plain node
    functions (Phase 6: no compiled subgraph wrappers — their boundaries
    re-applied the S-2 reducers). When ``checkpointer`` is provided the graph is
    compiled with it (required for HITL interrupts to persist). ``metadata``,
    when provided, is attached to the compiled graph as ``default_metadata``
    (merge it into invocation configs via :func:`build_invocation_config`)
    so tracing backends (LangSmith) and the local callback recorder can see it.
    """
    graph = StateGraph(SCAState)
    # Phase 6: plain node functions registered directly (build_*_subgraph()
    # still exports them for compatibility, but add_node is typed for the raw
    # async functions, and compiled wrappers re-applied the S-2 reducers).
    graph.add_node("ingest", ingest_node)
    graph.add_node("supervisor", supervisor)
    graph.add_node("safety_stock_escalation", safety_stock_escalation)
    graph.add_node("normalize", normalize_node)
    graph.add_node("inventory", inventory_node)
    graph.add_node("supplier", supplier_node)
    graph.add_node("logistics", logistics_node)
    graph.add_node("risk", risk_node)
    graph.add_node("plan", plan_node)
    graph.add_node("hitl_gate", hitl_gate_node)
    graph.add_node("execute", execute_node)
    graph.add_node("responder", responder)
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "escalate": "safety_stock_escalation",
            "normalize": "normalize",
            "responder": "responder",
        },
    )
    graph.add_edge("safety_stock_escalation", "normalize")
    graph.add_edge("normalize", "inventory")
    graph.add_edge("inventory", "supplier")
    graph.add_edge("supplier", "logistics")
    graph.add_edge("logistics", "risk")
    graph.add_edge("risk", "plan")
    graph.add_edge("plan", "hitl_gate")
    graph.add_conditional_edges(
        "hitl_gate",
        route_after_hitl,
        {
            "execute": "execute",
            "responder": "responder",
        },
    )
    graph.add_edge("execute", "responder")
    graph.add_edge("responder", END)
    compiled = graph.compile(checkpointer=checkpointer)
    if metadata is not None:
        # attached for tracing; merged into configs by build_invocation_config
        compiled_any: Any = compiled
        compiled_any.default_metadata = dict(metadata)
    return compiled
