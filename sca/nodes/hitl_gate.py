"""HITL gate node: deterministic human-in-the-loop interrupt (ADR-002).

Reads ``state["pending_actions"][-1]`` (Phase 1 Option B selection rule). If
there is no pending action, or :func:`sca.guardrails.hitl.should_interrupt`
says no, the gate passes through with ``approval_status="approved"``. Otherwise
it calls ``langgraph.types.interrupt`` with the proposal payload and pauses;
the operator resumes with ``{"status": "approved" | "rejected" | "edited",
"edits": {...}}`` via ``Command(resume=...)``.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from sca.config import get_settings
from sca.guardrails.hitl import should_interrupt
from sca.guardrails.rules import check_supplier_concentration
from sca.schemas.state import SCAState

__all__ = ["hitl_gate_node"]

NodeUpdate = dict[str, Any]


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


async def hitl_gate_node(state: SCAState) -> NodeUpdate:
    """Interrupt on the latest pending action when the HITL rules require it."""
    settings = get_settings()
    pending = state.get("pending_actions") or []
    if not pending:
        return {
            "approval_status": "approved",
            "messages": [
                {"role": "assistant", "content": "hitl_gate: no pending action; pass through"}
            ],
        }

    action = pending[-1]  # Phase 1 Option B: consumers select pending_actions[-1]
    concentration_ok = not check_supplier_concentration(
        state.get("supplier_df", {}), settings.sca_supplier_concentration_threshold
    )
    confidence = _as_float(action.get("confidence"))
    risk_level = state.get("risk_level", "low")

    if not should_interrupt(action, risk_level, concentration_ok, confidence, settings):
        return {
            "approval_status": "approved",
            "messages": [
                {
                    "role": "assistant",
                    "content": "hitl_gate: auto-approved (no HITL trigger) "
                    f"action={action.get('action_type')} confidence={confidence}",
                }
            ],
        }

    payload = {
        "proposed_action": action,
        "reason": action.get("reason"),
        "impact_scope": action.get("impact_scope"),
        "confidence": confidence,
        "evidence_refs": list(action.get("evidence_refs", [])),
        "required_role": action.get("required_role"),
    }
    resume = interrupt(payload)

    if isinstance(resume, dict):
        status = str(resume.get("status", "approved"))
        edits = resume.get("edits")
        approver = resume.get("approver")
    else:
        status = str(resume) if resume is not None else "approved"
        edits = None
        approver = None

    # Stamp the server-verified approver identity (from the auth token, via
    # the API resume payload) into user_context so execute_node records
    # decided_by from the TOKEN — never from the request body or a
    # client-supplied user_context (last-write-wins channel).
    context_update: dict[str, Any] = {}
    if approver:
        context_update["user_context"] = {
            **state.get("user_context", {}),
            "approver": str(approver),
        }

    if status == "rejected":
        return {
            "approval_status": "rejected",
            **context_update,
            "messages": [
                {"role": "assistant", "content": "hitl_gate: operator REJECTED the proposal"}
            ],
        }
    if status == "edited":
        return {
            "approval_status": "edited",
            "current_action_edits": dict(edits) if isinstance(edits, dict) else {},
            **context_update,
            "messages": [
                {"role": "assistant", "content": "hitl_gate: operator EDITED the proposal"}
            ],
        }
    return {
        "approval_status": "approved",
        **context_update,
        "messages": [{"role": "assistant", "content": "hitl_gate: operator APPROVED the proposal"}],
    }
