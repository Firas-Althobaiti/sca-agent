"""Integration: ingest node against the mock backend (end-to-end)."""

from __future__ import annotations

from typing import Any

from sca.graphs.subgraphs import ingest_node


async def test_ingest_populates_five_freshness_entries_with_fetched_at() -> None:
    result = await ingest_node({"thread_id": "it-ingest", "user_context": {"tenant_id": "acme"}})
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
    result = await ingest_node({"thread_id": "it-ingest-2", "user_context": {"tenant_id": "acme"}})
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


class _DupSignalsBackend:
    """Stub backend whose risk feed returns one duplicated signal."""

    async def fetch_inventory(self) -> list[dict[str, Any]]:
        return [
            {
                "sku": "SKU-X",
                "warehouse": "WH",
                "on_hand": 10,
                "in_transit": 0,
                "committed": 0,
                "daily_demand": 1,
                "fetched_at": "2026-12-07T00:00:00+00:00",
            }
        ]

    async def fetch_suppliers(self) -> list[dict[str, Any]]:
        return [
            {
                "supplier": "ACME SUPPLIES",
                "country": "US",
                "share": 0.55,
                "spend": 1.0,
                "fetched_at": "2026-12-07T00:00:00+00:00",
            }
        ]

    async def fetch_freight_quotes(self, origin: str, destination: str) -> list[dict[str, Any]]:
        return [
            {
                "quote_id": "Q-1",
                "origin": origin,
                "destination": destination,
                "eta_variance_days": 1.0,
                "fetched_at": "2026-12-07T00:00:00+00:00",
            }
        ]

    async def fetch_risk_signals(self, regions: list[str]) -> list[dict[str, Any]]:
        base: dict[str, Any] = {
            "source": "port_watch",
            "severity": 0.7,
            "affected_regions": ["apac", "sha"],
            "fetched_at": "2026-12-07T00:00:00+00:00",
        }
        return [
            {**base, "signal_id": "SIG-1", "raw_excerpt": "kept verbatim"},
            {
                **base,
                "signal_id": "SIG-2",
                "affected_regions": ["SHA", "APAC"],  # same key after slugging
                "raw_excerpt": "duplicate dropped",
            },
        ]

    async def screen_sanctions(self, entity: str, country: str) -> dict[str, Any]:
        return {"matched": False, "score": 0.0, "fetched_at": "2026-12-07T00:00:00+00:00"}


async def test_ingest_dedupes_signals_at_the_single_writer(monkeypatch: Any) -> None:
    # S-2: disruption_signals has an operator.add reducer, so ingest is its
    # only writer and must dedupe before emitting (Phase 6 single-writer rule).
    monkeypatch.setattr(
        "sca.graphs.subgraphs.ingest.get_backend", lambda settings: _DupSignalsBackend()
    )
    result = await ingest_node(
        {"thread_id": "it-ingest-dedupe", "user_context": {"tenant_id": "acme"}}
    )
    signals = result["disruption_signals"]
    assert [s["signal_id"] for s in signals] == ["SIG-1"]
    assert signals[0]["raw_excerpt"] == "kept verbatim"
    assert signals[0]["affected_regions"] == ["APAC", "SHA"]
