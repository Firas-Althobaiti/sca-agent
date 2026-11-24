"""Deterministic HITL interrupt rules (pure functions, C-1-style).

``should_interrupt`` decides whether the latest proposal in
``pending_actions[-1]`` must pause the graph for a human decision before
``sca/nodes/execute.py`` may touch any side-effect tool (SI-1, ADR-002).

Triggers (any one is enough — fail-safe direction):

- ``action["action_type"]`` is a side-effecting action type
  (``switch_supplier`` / ``create_purchase_order`` / ``adjust_safety_stock``);
- ``confidence`` is below ``settings.sca_hitl_confidence_floor``;
- the supplier book violates the concentration threshold
  (``supplier_concentration_ok`` is False);
- ``risk_level`` is ``"critical"`` (e.g. a safety-stock breach escalation).
"""

from __future__ import annotations

from typing import Any

from sca.config import Settings, get_settings
from sca.schemas.state import RiskLevel

__all__ = ["HITL_ACTION_TYPES", "should_interrupt"]

HITL_ACTION_TYPES: frozenset[str] = frozenset(
    {"switch_supplier", "create_purchase_order", "adjust_safety_stock"}
)
"""Side-effecting action vocabulary; mirrors ``plan.ACTION_TYPES`` (SI-1)."""


def should_interrupt(
    action: dict[str, Any],
    risk_level: RiskLevel,
    supplier_concentration_ok: bool,
    confidence: float,
    settings: Settings | None = None,
) -> bool:
    """True if the proposed ``action`` requires human approval before execution.

    Pure with respect to its arguments; when ``settings`` is omitted the
    process-wide :func:`sca.config.get_settings` instance is used (the only
    module allowed to read the environment).
    """
    settings = settings if settings is not None else get_settings()
    if str(action.get("action_type", "")) in HITL_ACTION_TYPES:
        return True
    if confidence < settings.sca_hitl_confidence_floor:
        return True
    if not supplier_concentration_ok:
        return True
    if risk_level == "critical":
        return True
    return False
