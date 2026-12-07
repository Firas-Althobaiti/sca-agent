"""Ingest subgraph: pull all five sources through the `DataBackend` (no LLM call).

Writes ``inventory_snapshot`` (split-orient dict with derived ``days_of_cover``
/``at_risk`` columns, S-1), ``supplier_df`` (split-orient), ``freight_quotes``
(raw records), ``disruption_signals``, and ``data_freshness`` (per-source dict
keyed by source with ``fetched_at`` and ``sla_met``, B-1). Tenant scope is read
from ``user_context``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from sca.clients import get_backend
from sca.config import get_settings
from sca.guardrails.rules import check_data_staleness, days_of_cover, dedupe_signals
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
    """Fetch all sources via the backend and write the freshness ledger.

    A caller-seeded ``inventory_snapshot`` marks the input as an authoritative
    probe snapshot (routing/e2e tests, eval gold): seeded fields win and the
    backend is NOT consulted, so a seeded empty inventory/supplier book stays
    empty and ``plan`` proposes nothing on it (Phase 5 Step 0a safe path).
    Unseeded runs (demo, API) fetch all five sources from the backend (B-1).
    """
    settings = get_settings()
    if state.get("inventory_snapshot"):
        # caller-seeded snapshot wins (routing e2e tests rely on this) — probe
        # mode: the whole seeded input is authoritative, no backend fetch
        probe_update: dict[str, Any] = {
            "messages": [
                {
                    "role": "system",
                    "content": "ingest: caller-seeded snapshot respected (probe mode; "
                    "backend not consulted)",
                }
            ]
        }
        if not state.get("thread_id"):
            probe_update["thread_id"] = "mock-run"
        return probe_update

    backend = get_backend(settings)
    inventory = await backend.fetch_inventory()
    suppliers = await backend.fetch_suppliers()
    quotes = await backend.fetch_freight_quotes("ANY", "ANY")
    signals = await backend.fetch_risk_signals([])
    sanctions = await backend.screen_sanctions(
        state.get("user_context", {}).get("tenant_id", "tenant"), "*"
    )

    now = datetime.now(UTC).isoformat()
    fetched = {
        "inventory": inventory[0].get("fetched_at") if inventory else now,
        "suppliers": suppliers[0].get("fetched_at") if suppliers else now,
        "freight_quotes": quotes[0].get("fetched_at") if quotes else now,
        "risk_signals": signals[0].get("fetched_at") if signals else now,
        "sanctions": sanctions.get("fetched_at", now),
    }
    freshness: dict[str, dict[str, Any]] = {
        source: {
            "fetched_at": fetched[source],
            "sla_met": not check_data_staleness(
                {"fetched_at": fetched[source], "now": now}, settings.sca_data_staleness_sla_minutes
            ),
        }
        for source in _SOURCES
    }

    supplier_df = _split_dict(suppliers)
    fresh_ok = sum(1 for f in freshness.values() if f["sla_met"])
    # ingest is the SINGLE writer of the disruption_signals channel (S-2
    # operator.add): dedupe here so no downstream node ever re-emits it.
    signals = dedupe_signals(signals)
    update: dict[str, Any] = {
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
    if not state.get("thread_id"):
        update["thread_id"] = "mock-run"
    if not state.get("inventory_snapshot"):
        # caller-seeded snapshot wins (routing e2e tests rely on this)
        docs = [days_of_cover(r) for r in inventory]
        update["inventory_snapshot"] = _split_dict(
            inventory,
            extra={
                "days_of_cover": [round(d, 2) for d in docs],
                "at_risk": [d < settings.sca_safety_stock_days for d in docs],
            },
        )
    return update


def build_ingest_subgraph() -> Callable[[SCAState], Awaitable[dict[str, Any]]]:
    """Return the ingest node function (Phase 6: plain node, no compiled subgraph).

    Compiled single-node subgraphs sharing the parent ``SCAState`` re-applied
    the ``operator.add`` reducers at every boundary and multiplied the
    append-only channels; the top-level graph now registers plain node
    functions directly.
    """
    return ingest_node
