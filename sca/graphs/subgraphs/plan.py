"""Plan subgraph: PROPOSES an action — never executes (SI-1, ADR-002).

This module does not import or reference any side-effect tool; proposals are
appended to ``pending_actions`` (Phase 1 decision B: plural, append-only;
``hitl_gate``/``execute`` select ``pending_actions[-1]``). If no action is
warranted, nothing is appended and a "no action" message is written.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sca.config import get_settings
from sca.guardrails.rules import check_supplier_concentration, days_of_cover, split_rows
from sca.schemas.state import SCAState

__all__ = ["ACTION_TYPES", "build_plan_subgraph", "plan_node"]

ACTION_TYPES = ("switch_supplier", "create_purchase_order", "adjust_safety_stock")

_CONFIDENCE_BY_LEVEL = {"critical": 0.95, "high": 0.85, "medium": 0.70, "low": 0.60}


async def plan_node(state: SCAState) -> dict[str, Any]:
    """Read ``risk_level`` / ``inventory_snapshot`` / ``supplier_df`` and propose."""
    settings = get_settings()
    risk_level = state.get("risk_level", "low")
    rows = split_rows(state.get("inventory_snapshot", {}))
    under_stock = any(days_of_cover(r) < settings.sca_safety_stock_days for r in rows)
    concentrated = check_supplier_concentration(
        state.get("supplier_df", {}), settings.sca_supplier_concentration_threshold
    )

    if concentrated:
        action_type = "switch_supplier"
        reason = (
            f"supplier concentration above {settings.sca_supplier_concentration_threshold} "
            "of spend; propose qualifying an alternative supplier"
        )
        impact_scope = "sourcing"
    elif under_stock:
        action_type = "create_purchase_order"
        reason = (
            f"SKUs under {settings.sca_safety_stock_days}-day safety stock; "
            "propose replenishment PO"
        )
        impact_scope = "inventory"
    elif risk_level in {"high", "critical"}:
        action_type = "adjust_safety_stock"
        reason = f"risk level {risk_level}; propose raising safety stock buffers"
        impact_scope = "inventory_policy"
    else:
        return {
            "messages": [
                {"role": "assistant", "content": "plan: no action warranted (risk low, stock ok)"}
            ]
        }

    evidence_refs = [
        *(f"signal:{s.get('signal_id')}" for s in state.get("disruption_signals", [])),
        *(f"sku:{r.get('sku')}" for r in rows if days_of_cover(r) < settings.sca_safety_stock_days),
    ]
    proposal = {
        "action_type": action_type,
        "reason": reason,
        "impact_scope": impact_scope,
        "confidence": _CONFIDENCE_BY_LEVEL.get(risk_level, 0.60),
        "evidence_refs": evidence_refs,
        "required_role": "supply_chain_manager",
    }
    return {
        "pending_actions": [proposal],
        "approval_status": "pending",  # Phase 3: proposal awaits the HITL gate
        "messages": [
            {
                "role": "assistant",
                "content": f"plan: proposed {action_type} (confidence={proposal['confidence']}); "
                "awaiting human approval",
            }
        ],
    }


def build_plan_subgraph() -> Callable[[SCAState], Awaitable[dict[str, Any]]]:
    """Return the plan node function (Phase 6: plain node, no compiled subgraph).

    Compiled single-node subgraphs sharing the parent ``SCAState`` re-applied
    the ``operator.add`` reducers at every boundary and multiplied the
    append-only channels; the top-level graph now registers plain node
    functions directly.
    """
    return plan_node
