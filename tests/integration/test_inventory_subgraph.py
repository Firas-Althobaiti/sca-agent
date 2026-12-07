"""Integration: inventory subgraph exception list vs fixture formula."""

from __future__ import annotations

import json
from pathlib import Path

from sca.config import get_settings
from sca.graphs.subgraphs import ingest_node, inventory_node
from sca.guardrails.rules import days_of_cover

FIXTURES = Path(__file__).resolve().parents[2] / "sca" / "clients" / "fixtures"


async def test_inventory_exceptions_match_fixture_under_stock_skus() -> None:
    settings = get_settings()
    inp: dict = {"thread_id": "it-inv", "user_context": {"tenant_id": "acme"}}
    state = {**inp, **await ingest_node(inp)}
    result = await inventory_node(state)

    fixture_rows = json.loads((FIXTURES / "inventory.json").read_text(encoding="utf-8"))
    expected = sorted(
        r["sku"] for r in fixture_rows if days_of_cover(r) < settings.sca_safety_stock_days
    )
    flagged = sorted(f["sku"] for f in result["reasoning_view"]["flagged_skus"])
    assert flagged == expected
    summary = " ".join(str(m.get("content")) for m in result["messages"])
    for sku in expected:
        assert sku in summary
