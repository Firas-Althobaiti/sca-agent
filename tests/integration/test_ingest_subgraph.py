"""Integration: ingest subgraph against the mock backend (end-to-end)."""

from __future__ import annotations

from sca.graphs.subgraphs import build_ingest_subgraph


async def test_ingest_populates_five_freshness_entries_with_fetched_at() -> None:
    result = await build_ingest_subgraph().ainvoke(
        {"thread_id": "it-ingest", "user_context": {"tenant_id": "acme"}}
    )
    freshness = result["data_freshness"]
    assert len(freshness) == 5
    assert set(freshness) == {
        "inventory",
        "suppliers",
        "freight_quotes",
        "risk_signals",
        "sanctions",
    }
    assert all("fetched_at" in e and e["fetched_at"] for e in freshness.values())  # B-1
    assert all("sla_met" in e for e in freshness.values())


async def test_ingest_writes_snapshots_with_fetched_at() -> None:
    result = await build_ingest_subgraph().ainvoke(
        {"thread_id": "it-ingest-2", "user_context": {"tenant_id": "acme"}}
    )
    inventory = result["inventory_snapshot"]
    assert {"columns", "index", "data"} <= set(inventory)  # split-orient dict (S-1)
    assert len(inventory["data"]) >= 8
    assert len({row[inventory["columns"].index("warehouse")] for row in inventory["data"]}) >= 2
    assert all("fetched_at" in inventory["columns"] for _ in [0])  # B-1
    assert all("fetched_at" in r for r in result["freight_quotes"])  # B-1
    # supplier_df is split-orient (S-1)
    supplier_df = result["supplier_df"]
    assert {"columns", "index", "data"} <= set(supplier_df)
    assert "supplier" in supplier_df["columns"]
    # derived columns present for the Phase 1 routing check
    assert "days_of_cover" in inventory["columns"]
    assert "at_risk" in inventory["columns"]
