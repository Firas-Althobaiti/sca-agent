"""Integration: normalize subgraph — upper-case slugs + signal dedupe (Flag 2)."""

from __future__ import annotations

from typing import Any

from sca.graphs.subgraphs import build_normalize_subgraph, normalize_node
from sca.guardrails.rules import split_rows
from sca.schemas.state import SCAState


def _seed() -> SCAState:
    return {
        "thread_id": "it-normalize",
        "inventory_snapshot": {
            "columns": ["sku", "warehouse", "on_hand", "daily_demand"],
            "index": [0, 1],
            "data": [
                ["sku-a", "wh east", 100, 10],
                ["Sku-B", "WH-WEST", 500, 5],
            ],
        },
        "supplier_df": {
            "columns": ["supplier", "country", "share", "spend", "fetched_at"],
            "index": [0],
            "data": [["acme supplies", "us", 0.55, 550000.0, "2026-11-22T12:00:00+00:00"]],
        },
        "freight_quotes": [
            {
                "quote_id": "Q-1",
                "origin": "sha",
                "destination": "lax",
                "eta_variance_days": 4.5,
                "fetched_at": "2026-11-22T12:00:00+00:00",
            }
        ],
        "disruption_signals": [
            {
                "signal_id": "SIG-1",
                "source": "port_watch",
                "severity": 0.7,
                "affected_regions": ["apac", "sha"],
                "raw_excerpt": "first excerpt kept verbatim",
            },
            {
                "signal_id": "SIG-2",
                "source": "port_watch",
                "severity": 0.7,
                "affected_regions": ["SHA", "APAC"],  # same key after slugging -> duplicate
                "raw_excerpt": "duplicate excerpt must be dropped",
            },
            {
                "signal_id": "SIG-3",
                "source": "weather_feed",
                "severity": 0.6,
                "affected_regions": ["gulf"],
                "raw_excerpt": "distinct signal is kept",
            },
        ],
    }


async def test_sku_supplier_region_slugs_are_upper_case() -> None:
    result = await build_normalize_subgraph().ainvoke(_seed())

    inv_rows = split_rows(result["inventory_snapshot"])
    assert [r["sku"] for r in inv_rows] == ["SKU-A", "SKU-B"]
    assert [r["warehouse"] for r in inv_rows] == ["WH EAST", "WH-WEST"]

    supplier_rows = split_rows(result["supplier_df"])
    assert supplier_rows[0]["supplier"] == "ACME SUPPLIES"
    assert supplier_rows[0]["country"] == "US"

    assert result["freight_quotes"][0]["origin"] == "SHA"
    assert result["freight_quotes"][0]["destination"] == "LAX"


async def test_duplicate_signals_dedupe_while_preserving_raw_excerpt() -> None:
    # The node's returned update carries the deduped signal list; keys are
    # (source, severity, affected_regions) after region slugging.
    update = await normalize_node(_seed())
    signals: list[dict[str, Any]] = update["disruption_signals"]
    assert len(signals) == 2
    by_id = {s["signal_id"]: s for s in signals}
    assert by_id["SIG-1"]["raw_excerpt"] == "first excerpt kept verbatim"
    assert "SIG-2" not in by_id  # duplicate of SIG-1 dropped
    assert by_id["SIG-1"]["affected_regions"] == ["APAC", "SHA"]
    assert by_id["SIG-3"]["raw_excerpt"] == "distinct signal is kept"


async def test_subgraph_end_to_end_keeps_unique_signals() -> None:
    result = await build_normalize_subgraph().ainvoke(_seed())
    contents = " ".join(str(m.get("content")) for m in result["messages"])
    assert "2 unique signals" in contents
