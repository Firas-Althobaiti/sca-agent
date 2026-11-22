"""Inventory subgraph: safety-stock exception analysis (no LLM call).

Formula (documented per Phase 2 brief): a SKU is under safety stock iff
``on_hand + in_transit - committed < safety_stock_days * daily_demand``,
i.e. ``days_of_cover = (on_hand + in_transit - committed) / daily_demand``
(``daily_demand`` comes from the fixture record) is below
``settings.sca_safety_stock_days``. Uses ``build_reasoning_view(state,
"inventory")`` so only the flagged-SKU subset is exposed for LLM context
(S-4). Never reads ``supplier_df``.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.config import get_settings
from sca.guardrails.rules import available_units, days_of_cover, split_rows
from sca.schemas.state import SCAState
from sca.state.view_builder import build_reasoning_view

__all__ = ["build_inventory_subgraph", "inventory_node"]


async def inventory_node(state: SCAState) -> dict[str, Any]:
    """Flag under-stock SKUs and write a concise exception summary."""
    settings = get_settings()
    rows = split_rows(state.get("inventory_snapshot", {}))
    exceptions = [
        {
            "sku": r.get("sku"),
            "days_of_cover": round(days_of_cover(r), 2),
            "available_units": available_units(r),
        }
        for r in rows
        if days_of_cover(r) < settings.sca_safety_stock_days
    ]
    columns = list(rows[0].keys()) if rows else []
    data = [[r.get(c) for c in columns] for r in rows]
    columns = [*columns, "days_of_cover", "at_risk"]
    for row, r in zip(data, rows, strict=False):
        doc = days_of_cover(r)
        row.extend([round(doc, 2), doc < settings.sca_safety_stock_days])
    inventory_snapshot = {"columns": columns, "index": list(range(len(rows))), "data": data}

    view = build_reasoning_view({**state, "inventory_snapshot": inventory_snapshot}, "inventory")
    if exceptions:
        summary = "inventory exceptions (under safety stock): " + ", ".join(
            f"{e['sku']} (days_of_cover={e['days_of_cover']})" for e in exceptions
        )
    else:
        summary = "inventory: all SKUs within safety stock"
    return {
        "inventory_snapshot": inventory_snapshot,
        "reasoning_view": view,
        "messages": [{"role": "assistant", "content": summary}],
    }


def build_inventory_subgraph() -> CompiledStateGraph[SCAState]:
    """Compile the inventory subgraph (single node, shares SCAState)."""
    graph = StateGraph(SCAState)
    graph.add_node("inventory", inventory_node)
    graph.add_edge(START, "inventory")
    graph.add_edge("inventory", END)
    return graph.compile()
