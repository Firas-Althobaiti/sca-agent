"""Normalize subgraph: canonical IDs + signal dedupe (no LLM call).

IDs (SKU / supplier / warehouse / lane / region) are canonicalized to
upper-case slugs (``" ".join(value.upper().split())``). Disruption signals are
deduplicated by ``(source, severity, affected_regions)``; the ``raw_excerpt``
field is preserved verbatim.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.guardrails.rules import split_rows
from sca.schemas.state import SCAState

__all__ = ["build_normalize_subgraph", "normalize_node", "slug"]


def slug(value: Any) -> str:
    """Upper-case slug: collapse whitespace, upper-case (e.g. 'Delta Metals' -> 'DELTA METALS')."""
    return " ".join(str(value).upper().split())


async def normalize_node(state: SCAState) -> dict[str, Any]:
    """Canonicalize IDs in snapshots and dedupe disruption signals."""
    inv_rows = split_rows(state.get("inventory_snapshot", {}))
    inventory = [
        {**r, "sku": slug(r.get("sku", "")), "warehouse": slug(r.get("warehouse", ""))}
        for r in inv_rows
    ]
    inv_columns = list(inventory[0].keys()) if inventory else []
    inventory_snapshot = {
        "columns": inv_columns,
        "index": list(range(len(inventory))),
        "data": [[r.get(c) for c in inv_columns] for r in inventory],
    }
    quotes = [
        {**q, "origin": slug(q.get("origin", "")), "destination": slug(q.get("destination", ""))}
        for q in state.get("freight_quotes", [])
    ]
    seen: set[tuple[Any, Any, tuple[str, ...]]] = set()
    signals: list[dict[str, Any]] = []
    for s in state.get("disruption_signals", []):
        regions = tuple(sorted(slug(r) for r in s.get("affected_regions", [])))
        key = (s.get("source"), s.get("severity"), regions)
        if key in seen:
            continue
        seen.add(key)
        signals.append({**s, "affected_regions": list(regions)})  # raw_excerpt untouched

    supplier_rows = split_rows(state.get("supplier_df", {}))
    supplier_df = {
        "columns": ["supplier", "country", "share", "spend", "fetched_at"] if supplier_rows else [],
        "index": list(range(len(supplier_rows))),
        "data": [
            [
                slug(r.get("supplier", "")),
                slug(r.get("country", "")),
                r.get("share"),
                r.get("spend"),
                r.get("fetched_at"),
            ]
            for r in supplier_rows
        ],
    }
    return {
        "inventory_snapshot": inventory_snapshot,
        "freight_quotes": quotes,
        "disruption_signals": signals,
        "supplier_df": supplier_df,
        "messages": [
            {
                "role": "system",
                "content": f"normalize: {len(inventory)} SKUs, {len(signals)} unique signals, "
                f"{len(supplier_rows)} suppliers canonicalized",
            }
        ],
    }


def build_normalize_subgraph() -> CompiledStateGraph[SCAState]:
    """Compile the normalize subgraph (single node, shares SCAState)."""
    graph = StateGraph(SCAState)
    graph.add_node("normalize", normalize_node)
    graph.add_edge(START, "normalize")
    graph.add_edge("normalize", END)
    return graph.compile()
