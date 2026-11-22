"""Supplier subgraph: concentration + sanctions screening (no LLM call).

Uses ``build_reasoning_view(state, "supplier")`` (S-4 slice) and
``check_supplier_concentration`` (C-1 rule). Sanctions verdicts come from the
backend; positive matches are recorded verbatim in the message and the LLM
must not override them.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.clients import get_backend
from sca.config import get_settings
from sca.guardrails.rules import check_supplier_concentration, split_rows
from sca.schemas.state import SCAState
from sca.state.view_builder import build_reasoning_view

__all__ = ["build_supplier_subgraph", "supplier_node"]


async def supplier_node(state: SCAState) -> dict[str, Any]:
    """Compute concentration and screen every supplier for sanctions matches."""
    settings = get_settings()
    backend = get_backend(settings)
    supplier_df = state.get("supplier_df", {})
    concentrated = check_supplier_concentration(
        supplier_df, settings.sca_supplier_concentration_threshold
    )
    screenings: list[dict[str, Any]] = []
    for row in split_rows(supplier_df):
        verdict = await backend.screen_sanctions(
            str(row.get("supplier", "")), str(row.get("country", ""))
        )
        screenings.append({"supplier": row.get("supplier"), **verdict})
    positives = [s for s in screenings if s.get("matched")]

    findings = [
        f"concentration {'VIOLATED' if concentrated else 'ok'} "
        f"(threshold={settings.sca_supplier_concentration_threshold}); "
        f"{len(positives)} sanctions match(es)"
    ]
    for s in screenings:
        if s.get("matched"):
            # verbatim record — must not be overridden downstream
            findings.append(
                f"SANCTIONS MATCH: {s['supplier']} -> {s.get('matched_entity')} "
                f"(score={s.get('score')}, fetched_at={s.get('fetched_at')})"
            )
        else:
            findings.append(f"sanctions clear: {s['supplier']} (score={s.get('score')})")
    view = build_reasoning_view(state, "supplier")
    return {
        "reasoning_view": view,
        "messages": [{"role": "assistant", "content": "supplier: " + "; ".join(findings)}],
    }


def build_supplier_subgraph() -> CompiledStateGraph[SCAState]:
    """Compile the supplier subgraph (single node, shares SCAState)."""
    graph = StateGraph(SCAState)
    graph.add_node("supplier", supplier_node)
    graph.add_edge(START, "supplier")
    graph.add_edge("supplier", END)
    return graph.compile()
