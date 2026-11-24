"""Deterministic guardrail rules — see `sca.guardrails.rules` (C-1)."""

from sca.guardrails.hitl import HITL_ACTION_TYPES, should_interrupt
from sca.guardrails.rules import (
    RiskLevel,
    check_data_staleness,
    check_safety_stock,
    check_supplier_concentration,
    compute_risk_level,
    split_rows,
)

__all__ = [
    "HITL_ACTION_TYPES",
    "RiskLevel",
    "check_data_staleness",
    "check_safety_stock",
    "check_supplier_concentration",
    "compute_risk_level",
    "should_interrupt",
    "split_rows",
]
