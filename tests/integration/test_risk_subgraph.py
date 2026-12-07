"""Integration: risk subgraph writes the deterministic rule output."""

from __future__ import annotations

from sca.graphs.subgraphs import ingest_node, risk_node
from sca.guardrails.rules import compute_risk_level


async def test_risk_level_equals_compute_risk_level_for_fixture_signals() -> None:
    inp: dict = {"thread_id": "it-risk", "user_context": {"tenant_id": "acme"}}
    state = {**inp, **await ingest_node(inp)}
    result = await risk_node(state)
    signals = state["disruption_signals"]
    assert result["risk_level"] == compute_risk_level(signals)
    assert result["risk_level"] == "high"  # fixture severities 0.7 + 0.6 + 0.4 = 1.7
    assert "signal_count" not in result  # former assessment field removed in Phase 2.5
    assert all("fetched_at" in s for s in signals)  # B-1 on ingested records
