"""Integration: risk subgraph writes the deterministic rule output."""

from __future__ import annotations

from sca.graphs.subgraphs import build_ingest_subgraph, build_risk_subgraph
from sca.guardrails.rules import compute_risk_level


async def test_risk_level_equals_compute_risk_level_for_fixture_signals() -> None:
    state = await build_ingest_subgraph().ainvoke({"run_id": "it-risk", "tenant_id": "acme"})
    result = await build_risk_subgraph().ainvoke(state)
    signals = state["disruption_signals"]
    assert result["risk_level"] == compute_risk_level(signals)
    assert result["risk_level"] == "high"  # fixture severities 0.7 + 0.6 + 0.4 = 1.7
    assert result["risk_assessment"]["signal_count"] == len(signals)
    assert all("fetched_at" in s for s in signals)  # B-1 on ingested records
