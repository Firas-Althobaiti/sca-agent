"""Exhaustive branch coverage for sca.guardrails.rules (deterministic, C-1)."""

from __future__ import annotations

from sca.guardrails.rules import (
    check_data_staleness,
    check_safety_stock,
    check_supplier_concentration,
    compute_risk_level,
)

INVENTORY = {
    "columns": ["sku", "days_of_cover"],
    "index": [0, 1],
    "data": [["A", 10.0], ["B", 30.0]],
}
SUPPLIER = {
    "columns": ["supplier", "share"],
    "index": [0, 1],
    "data": [["Acme", 0.55], ["Beta", 0.45]],
}


def test_safety_stock_violation_true() -> None:
    assert check_safety_stock(INVENTORY, 21) is True  # SKU A: 10 < 21


def test_safety_stock_ok_false() -> None:
    assert check_safety_stock(INVENTORY, 5) is False  # 10 >= 5 and 30 >= 5


def test_safety_stock_empty_frame_false() -> None:
    assert check_safety_stock({}, 21) is False


def test_concentration_violation_true() -> None:
    assert check_supplier_concentration(SUPPLIER, 0.40) is True  # 0.55 >= 0.40


def test_concentration_ok_false() -> None:
    assert check_supplier_concentration(SUPPLIER, 0.60) is False


def test_concentration_from_spend_column() -> None:
    frame = {
        "columns": ["supplier", "spend"],
        "index": [0, 1],
        "data": [["Acme", 80.0], ["Beta", 20.0]],
    }
    assert check_supplier_concentration(frame, 0.40) is True  # 80/100 = 0.8
    assert check_supplier_concentration(frame, 0.90) is False


def test_staleness_age_minutes_true() -> None:
    assert check_data_staleness({"age_minutes": 20}, 15) is True


def test_staleness_age_minutes_false() -> None:
    assert check_data_staleness({"age_minutes": 5}, 15) is False


def test_staleness_iso_timestamps_true() -> None:
    fresh = {"fetched_at": "2026-11-22T12:00:00+00:00", "now": "2026-11-22T12:30:00+00:00"}
    assert check_data_staleness(fresh, 15) is True  # 30 min > 15


def test_staleness_iso_timestamps_false() -> None:
    fresh = {"fetched_at": "2026-11-22T12:00:00+00:00", "now": "2026-11-22T12:10:00+00:00"}
    assert check_data_staleness(fresh, 15) is False  # 10 min <= 15


def test_staleness_unknown_fails_safe_true() -> None:
    assert check_data_staleness({}, 15) is True


def test_risk_level_low() -> None:
    assert compute_risk_level([]) == "low"
    assert compute_risk_level([{"severity": 0.2}]) == "low"


def test_risk_level_medium() -> None:
    assert compute_risk_level([{"severity": 0.6}]) == "medium"


def test_risk_level_high() -> None:
    assert compute_risk_level([{"severity": 0.7}, {"severity": 0.6}]) == "high"  # 1.3


def test_risk_level_critical_single_severe_signal() -> None:
    assert compute_risk_level([{"severity": 0.95}]) == "critical"


def test_risk_level_critical_by_total_score() -> None:
    assert (
        compute_risk_level([{"severity": 0.8}, {"severity": 0.8}, {"severity": 0.8}]) == "critical"
    )
