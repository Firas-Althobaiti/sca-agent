"""Ingest subgraph: pull all five sources through the `DataBackend` (no LLM call).

Writes ``inventory_snapshot`` (raw records), ``supplier_df`` (split-orient,
S-1), ``freight_quotes``, ``disruption_signals``, and ``data_freshness`` (one
entry per source with ``fetched_at`` and ``sla_met``, B-1). Also derives
``inventory_df`` when absent so the Phase 1 routing check has a frame to read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from sca.clients import get_backend
from sca.config import get_settings
from sca.guardrails.rules import check_data_staleness, days_of_cover
from sca.schemas.state import SCAState

__all__ = ["build_ingest_subgraph", "ingest_node"]

_SOURCES = ("inventory", "suppliers", "freight_quotes", "risk_signals", "sanctions")


def _split_dict(
    records: list[dict[str, Any]], extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    columns = list(records[0].keys()) if records else []
    data = [[r.get(c) for c in columns] for r in records]
    if extra:
        for key, values in extra.items():
            columns.append(key)
            for row, value in zip(data, values, strict=False):
                row.append(value)
    return {"columns": columns, "index": list(range(len(records))), "data": data}


async def ingest_node(state: SCAState) -> dict[str, Any]:
    """Fetch all sources via the backend and write the freshness ledger."""
    settings = get_settings()
    backend = get_backend(settings)
    inventory = await backend.fetch_inventory()
    suppliers = await backend.fetch_suppliers()
    quotes = await backend.fetch_freight_quotes("ANY", "ANY")
    signals = await backend.fetch_risk_signals([])
    sanctions = await backend.screen_sanctions(state.get("tenant_id", "tenant"), "*")

    now = datetime.now(UTC).isoformat()
    fetched = {
        "inventory": inventory[0].get("fetched_at") if inventory else now,
        "suppliers": suppliers[0].get("fetched_at") if suppliers else now,
        "freight_quotes": quotes[0].get("fetched_at") if quotes else now,
        "risk_signals": signals[0].get("fetched_at") if signals else now,
        "sanctions": sanctions.get("fetched_at", now),
    }
    freshness = [
        {
            "source": source,
            "fetched_at": fetched[source],
            "sla_met": not check_data_staleness(
                {"fetched_at": fetched[source], "now": now}, settings.sca_data_staleness_sla_minutes
            ),
        }
        for source in _SOURCES
    ]

    supplier_df = _split_dict(suppliers)
    fresh_ok = sum(1 for f in freshness if f["sla_met"])
    update: dict[str, Any] = {
        "inventory_snapshot": inventory,
        "supplier_df": supplier_df,
        "freight_quotes": quotes,
        "disruption_signals": signals,
        "data_freshness": freshness,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"ingest: {len(inventory)} SKUs, {len(suppliers)} suppliers, "
                    f"{len(quotes)} quotes, {len(signals)} signals "
                    f"(freshness: {fresh_ok}/{len(freshness)} within SLA)"
                ),
            }
        ],
    }
    if not state.get("run_id"):
        update["run_id"] = "mock-run"
    if not state.get("inventory_df"):
        docs = [days_of_cover(r) for r in inventory]
        update["inventory_df"] = _split_dict(
            inventory,
            extra={
                "days_of_cover": [round(d, 2) for d in docs],
                "at_risk": [d < settings.sca_safety_stock_days for d in docs],
            },
        )
    return update


def build_ingest_subgraph() -> CompiledStateGraph[SCAState]:
    """Compile the ingest subgraph (single node, shares SCAState)."""
    graph = StateGraph(SCAState)
    graph.add_node("ingest", ingest_node)
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", END)
    return graph.compile()
