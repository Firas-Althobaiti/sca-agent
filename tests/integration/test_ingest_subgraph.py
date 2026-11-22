"""Integration: ingest subgraph against the mock backend (end-to-end)."""

from __future__ import annotations

from sca.graphs.subgraphs import build_ingest_subgraph


async def test_ingest_populates_five_freshness_entries_with_fetched_at() -> None:
    result = await build_ingest_subgraph().ainvoke({"run_id": "it-ingest", "tenant_id": "acme"})
    freshness = result["data_freshness"]
    assert len(freshness) == 5
    assert {e["source"] for e in freshness} == {
        "inventory",
        "suppliers",
        "freight_quotes",
        "risk_signals",
        "sanctions",
    }
    assert all("fetched_at" in e and e["fetched_at"] for e in freshness)  # B-1
    assert all("sla_met" in e for e in freshness)


async def test_ingest_writes_snapshots_with_fetched_at() -> None:
    result = await build_ingest_subgraph().ainvoke({"run_id": "it-ingest-2", "tenant_id": "acme"})
    assert len(result["inventory_snapshot"]) >= 8
    assert len({r["warehouse"] for r in result["inventory_snapshot"]}) >= 2
    assert all("fetched_at" in r for r in result["inventory_snapshot"])  # B-1
    assert all("fetched_at" in r for r in result["freight_quotes"])  # B-1
    # supplier_df is split-orient (S-1)
    supplier_df = result["supplier_df"]
    assert {"columns", "index", "data"} <= set(supplier_df)
    assert "supplier" in supplier_df["columns"]
    # inventory_df derived for the Phase 1 routing check
    assert "days_of_cover" in result["inventory_df"]["columns"]
