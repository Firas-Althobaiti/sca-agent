"""Reasoning-view builder — S-4: no full DataFrame ever enters an LLM prompt.

Pure function over `SCAState`. It operates only on the already-serialized
split-orient dicts (S-1/S-3), so there is no pandas import at module top (or
anywhere): if a caller ever passes a real DataFrame inside state, it must be
converted at the DataFrame construction boundary, not here.
"""

from __future__ import annotations

from typing import Any, Literal

from sca.guardrails.rules import compute_risk_level, split_rows
from sca.schemas.state import SCAState

__all__ = ["TaskType", "build_reasoning_view"]

TaskType = Literal["inventory", "risk", "logistics", "supplier"]


def _as_float_share(row: dict[str, Any]) -> float:
    try:
        return float(row.get("share", 0.0))
    except (TypeError, ValueError):
        return 0.0


def build_reasoning_view(state: SCAState, task_type: TaskType) -> dict[str, Any]:
    """Return only the task-relevant, S-4-safe slice of ``state``.

    - ``inventory``: counts plus the *flagged SKUs only* (never the full frame).
    - ``risk``: signal counts by kind, computed risk level, risk assessment.
    - ``logistics``: shipment/delay counts and the lane list from freight data.
    - ``supplier``: supplier count and the top suppliers by share (Phase 2).
    """
    if task_type == "inventory":
        rows = split_rows(state.get("inventory_df", {}))
        flagged = [r for r in rows if bool(r.get("at_risk", False))]
        return {
            "task_type": task_type,
            "total_skus": len(rows),
            "flagged_count": len(flagged),
            "flagged_skus": [
                {"sku": r.get("sku"), "days_of_cover": r.get("days_of_cover")} for r in flagged
            ],
        }
    if task_type == "risk":
        signals = state.get("disruption_signals", [])
        by_kind: dict[str, int] = {}
        for signal in signals:
            kind = str(signal.get("kind", "unknown"))
            by_kind[kind] = by_kind.get(kind, 0) + 1
        return {
            "task_type": task_type,
            "signal_count": len(signals),
            "signals_by_kind": by_kind,
            "risk_level": compute_risk_level(signals),
            "risk_assessment": state.get("risk_assessment", {}),
        }
    if task_type == "supplier":
        rows = split_rows(state.get("supplier_df", {}))
        ranked = sorted(rows, key=lambda r: _as_float_share(r), reverse=True)
        return {
            "task_type": task_type,
            "supplier_count": len(rows),
            "top_suppliers": [
                {"supplier": r.get("supplier"), "share": r.get("share")} for r in ranked[:3]
            ],
        }
    # logistics
    rows = split_rows(state.get("freight_df", {}))
    delayed = sum(1 for r in rows if str(r.get("status", "")).lower() in {"delayed", "at_risk"})
    lanes = sorted({str(r.get("lane")) for r in rows if r.get("lane") is not None})
    return {
        "task_type": task_type,
        "shipment_count": len(rows),
        "delayed_count": delayed,
        "lanes": lanes,
    }
