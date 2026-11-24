"""Risk subgraph: deterministic risk level from disruption signals (no LLM call).

``risk_level`` is computed by ``compute_risk_level`` (C-1 rule) — never
LLM-chosen. Evidence refs (signal ids/kinds/severities) are written to messages.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.guardrails.rules import compute_risk_level
from sca.schemas.state import SCAState
from sca.state.view_builder import build_reasoning_view

__all__ = ["build_risk_subgraph", "risk_node"]


async def risk_node(state: SCAState) -> dict[str, Any]:
    """Aggregate signals into ``risk_level`` plus an evidence summary."""
    signals = state.get("disruption_signals", [])
    level = compute_risk_level(signals)
    if state.get("risk_level") == "critical":
        # A forced escalation (safety-stock breach, top_level Flag-3 fix) is
        # never downgraded by the signal score.
        level = "critical"
    score = sum(float(s.get("severity", 0.0)) for s in signals)
    evidence = [
        {
            "signal_id": s.get("signal_id"),
            "kind": s.get("kind"),
            "severity": s.get("severity"),
        }
        for s in signals
    ]
    view = build_reasoning_view(state, "risk")
    return {
        "risk_level": level,
        "reasoning_view": view,
        "messages": [
            {
                "role": "assistant",
                "content": (
                    f"risk: level={level} score={round(score, 3)} "
                    f"evidence={[e['signal_id'] for e in evidence]}"
                ),
            }
        ],
    }


def build_risk_subgraph() -> CompiledStateGraph[SCAState]:
    """Compile the risk subgraph (single node, shares SCAState)."""
    graph = StateGraph(SCAState)
    graph.add_node("risk", risk_node)
    graph.add_edge(START, "risk")
    graph.add_edge("risk", END)
    return graph.compile()
