"""Integration: logistics subgraph — quote aggregation + ETA variance (Flag 2)."""

from __future__ import annotations

from sca.graphs.subgraphs import build_ingest_subgraph, build_logistics_subgraph


async def test_three_freight_quotes_aggregate_correctly() -> None:
    state = await build_ingest_subgraph().ainvoke(
        {"thread_id": "it-logistics", "user_context": {"tenant_id": "acme"}}
    )
    assert len(state["freight_quotes"]) == 3  # fixture: Q-1, Q-2, Q-3

    result = await build_logistics_subgraph().ainvoke(state)
    content = result["messages"][-1]["content"]

    # 3 quotes; delayed = eta_variance_days >= 3.0 -> Q-1 (4.5), Q-2 (7.0) => 2 delayed
    assert "3 quotes" in content
    assert "2 delayed" in content
    # avg eta variance = (4.5 + 7.0 + 2.0) / 3 = 4.5
    assert "avg eta variance 4.5d" in content
    # lanes surfaced
    assert "SHA->LAX" in content
    assert "HAM->NYC" in content


async def test_eta_variance_surfaced_in_reasoning_view() -> None:
    state = await build_ingest_subgraph().ainvoke(
        {"thread_id": "it-logistics-view", "user_context": {"tenant_id": "acme"}}
    )
    result = await build_logistics_subgraph().ainvoke(state)
    view = result["reasoning_view"]
    assert view["task_type"] == "logistics"
    assert view["shipment_count"] == 3
    assert view["delayed_count"] == 2
    assert view["lanes"] == ["HAM->NYC", "SHA->LAX"]
    # per-quote ETA variance is what drives the delayed count (S-4-safe slice)
    variances = sorted(float(q["eta_variance_days"]) for q in state["freight_quotes"])
    assert variances == [2.0, 4.5, 7.0]
