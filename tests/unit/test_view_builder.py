"""Tests for sca.state.view_builder — S-4: no full DataFrame in the view."""

from __future__ import annotations

from typing import Any

from sca.schemas.state import SCAState
from sca.state.view_builder import build_reasoning_view

STATE: SCAState = {
    "inventory_snapshot": {
        "columns": ["sku", "days_of_cover", "at_risk"],
        "index": [0, 1, 2],
        "data": [["A", 5.0, True], ["B", 50.0, False], ["C", 60.0, False]],
    },
    "supplier_df": {"columns": ["supplier", "share"], "index": [0], "data": [["Acme", 0.55]]},
    "freight_quotes": [
        {
            "shipment": "S1",
            "origin": "SHA",
            "destination": "LAX",
            "status": "delayed",
            "eta_variance_days": 4.0,
            "fetched_at": "2026-11-23T00:00:00+00:00",
        },
        {
            "shipment": "S2",
            "origin": "HAM",
            "destination": "AMS",
            "status": "on_time",
            "eta_variance_days": 0.5,
            "fetched_at": "2026-11-23T00:00:00+00:00",
        },
    ],
    "disruption_signals": [
        {"kind": "port_congestion", "severity": 0.7},
        {"kind": "weather", "severity": 0.2},
    ],
    "risk_level": "high",
}


def _assert_no_full_frame(value: Any) -> None:
    """Recursively assert no dict looks like a serialized full frame."""
    if isinstance(value, dict):
        assert not ({"columns", "data"} <= set(value)), "full frame leaked into reasoning view"
        for v in value.values():
            _assert_no_full_frame(v)
    elif isinstance(value, list):
        for item in value:
            _assert_no_full_frame(item)


def test_inventory_view_contains_only_flagged_subset() -> None:
    view = build_reasoning_view(STATE, "inventory")
    assert view["task_type"] == "inventory"
    assert view["total_skus"] == 3
    assert view["flagged_count"] == 1  # S-4: only the flagged subset, not all 3 rows
    assert view["flagged_skus"] == [{"sku": "A", "days_of_cover": 5.0}]
    _assert_no_full_frame(view)


def test_risk_view_shape() -> None:
    view = build_reasoning_view(STATE, "risk")
    assert view["task_type"] == "risk"
    assert view["signal_count"] == 2
    assert view["signals_by_kind"] == {"port_congestion": 1, "weather": 1}
    assert view["risk_level"] == "medium"  # score 0.9: >= 0.5, < 1.2
    assert view["recorded_risk_level"] == "high"  # as written by the risk subgraph
    _assert_no_full_frame(view)


def test_logistics_view_shape() -> None:
    view = build_reasoning_view(STATE, "logistics")
    assert view["task_type"] == "logistics"
    assert view["shipment_count"] == 2
    assert view["delayed_count"] == 1
    assert view["lanes"] == ["HAM->AMS", "SHA->LAX"]
    _assert_no_full_frame(view)


def test_empty_state_is_safe_for_all_tasks() -> None:
    for task in ("inventory", "risk", "logistics"):
        view = build_reasoning_view(SCAState(), task)
        assert view["task_type"] == task
        _assert_no_full_frame(view)
