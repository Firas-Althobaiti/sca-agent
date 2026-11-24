"""Integration: supplier subgraph — concentration flag + sanctions match (Flag 2)."""

from __future__ import annotations

from sca.clients import get_backend
from sca.config import get_settings
from sca.graphs.subgraphs import (
    build_ingest_subgraph,
    build_normalize_subgraph,
    build_supplier_subgraph,
)
from sca.guardrails.rules import check_supplier_concentration


async def _normalized_state() -> dict:
    state = await build_ingest_subgraph().ainvoke(
        {"thread_id": "it-supplier", "user_context": {"tenant_id": "acme"}}
    )
    return await build_normalize_subgraph().ainvoke(state)


async def test_acme_055_share_flagged_by_concentration_check() -> None:
    state = await _normalized_state()
    settings = get_settings()
    # the 0.55-share supplier (Acme) violates the 0.40 threshold
    assert (
        check_supplier_concentration(
            state["supplier_df"], settings.sca_supplier_concentration_threshold
        )
        is True
    )
    result = await build_supplier_subgraph().ainvoke(state)
    content = " ".join(str(m.get("content")) for m in result["messages"])
    assert "concentration VIOLATED" in content
    assert "threshold=0.4" in content


async def test_delta_metals_cn_sanctions_match_verbatim_in_messages() -> None:
    backend = get_backend(get_settings())
    verdict = await backend.screen_sanctions("DELTA METALS", "CN")
    assert verdict["matched"] is True
    assert verdict["score"] == 0.97

    state = await _normalized_state()
    result = await build_supplier_subgraph().ainvoke(state)
    contents = [str(m.get("content")) for m in result["messages"]]
    sanctions_lines = [c for c in contents if "SANCTIONS MATCH" in c]
    assert sanctions_lines, "positive sanctions verdict must be recorded verbatim"
    line = sanctions_lines[0]
    assert "SANCTIONS MATCH: DELTA METALS" in line
    assert "Delta Metals Holdings (SDN list entry)" in line  # matched_entity verbatim
    assert "score=0.97" in line
    assert "fetched_at=" in line  # B-1
