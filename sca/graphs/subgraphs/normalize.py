"""Normalize node: canonical IDs (no LLM call).

IDs (SKU / supplier / warehouse / lane / region) are canonicalized to
upper-case slugs (``" ".join(value.upper().split())``). Signal dedupe moved to
the SINGLE writer of the ``disruption_signals`` channel (ingest, via
``guardrails.rules.dedupe_signals``): the channel has an ``operator.add``
reducer (S-2), so this node must NOT re-emit it — re-emitting from a second
writer duplicates every signal at the graph boundary (the v1.0.0 pilot
blocker). The node still reports the deduped count in its message.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sca.guardrails.rules import dedupe_signals, slug, split_rows
from sca.schemas.state import SCAState

__all__ = ["build_normalize_subgraph", "normalize_node", "slug"]


async def normalize_node(state: SCAState) -> dict[str, Any]:
    """Canonicalize IDs in snapshots; report the deduped signal count.

    Returns no ``disruption_signals`` key on purpose — ingest owns that
    reducer channel (see module docstring).
    """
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
    unique_signals = dedupe_signals(state.get("disruption_signals", []))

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
        "supplier_df": supplier_df,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"normalize: {len(inventory)} SKUs, {len(unique_signals)} unique signals, "
                    f"{len(supplier_rows)} suppliers canonicalized"
                ),
            }
        ],
    }


def build_normalize_subgraph() -> Callable[[SCAState], Awaitable[dict[str, Any]]]:
    """Return the normalize node function (Phase 6: plain node, no compiled subgraph).

    Compiled single-node subgraphs sharing the parent ``SCAState`` re-applied
    the ``operator.add`` reducers at every boundary and multiplied the
    append-only channels; the top-level graph now registers plain node
    functions directly.
    """
    return normalize_node
