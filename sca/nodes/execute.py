"""Execute node — the ONLY side-effect call site in the codebase (SI-1, ADR-002).

Reads ``state["pending_actions"][-1]`` (Phase 1 Option B), deep-merges
``state["current_action_edits"]`` when the HITL decision was ``edited``, and
computes ``idempotency_key = sha256(thread_id + canonical_json(action))``.

- approval (``approved``/``edited``): call
  :func:`sca.clients.side_effects.execute_side_effect` (idempotent) and append
  an audit record to ``executed_actions``;
- rejection (``rejected``): do NOT call the side-effect tool; append a
  ``status="rejected"`` audit record instead.

Duplicate executions (same thread, same idempotency key) return the prior
result and never append a second ``executed_actions`` entry.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sca.clients.side_effects import execute_side_effect
from sca.schemas.state import SCAState

__all__ = ["canonical_json", "compute_idempotency_key", "deep_merge", "execute_node"]

NodeUpdate = dict[str, Any]


def canonical_json(value: Any) -> str:
    """Deterministic JSON serialization used for idempotency keys."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def compute_idempotency_key(thread_id: str, action: dict[str, Any]) -> str:
    """``sha256(thread_id + canonical_json(action))``."""
    return hashlib.sha256((thread_id + canonical_json(action)).encode("utf-8")).hexdigest()


def deep_merge(base: dict[str, Any], edits: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``edits`` into a copy of ``base`` (edits win)."""
    merged = copy.deepcopy(base)
    for key, value in edits.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


async def execute_node(state: SCAState) -> NodeUpdate:
    """Execute the approved (or record the rejected) latest pending action."""
    pending = state.get("pending_actions") or []
    if not pending:
        return {
            "messages": [
                {"role": "assistant", "content": "execute: no pending action; nothing executed"}
            ]
        }

    action = copy.deepcopy(pending[-1])  # Phase 1 Option B: pending_actions[-1]
    edits = state.get("current_action_edits")
    if edits:
        action = deep_merge(action, edits)

    status = state.get("approval_status") or "approved"
    thread_id = state.get("thread_id") or "unknown-thread"
    idempotency_key = compute_idempotency_key(thread_id, action)
    decided_at = datetime.now(UTC).isoformat()
    decided_by = str(state.get("user_context", {}).get("approver") or "hitl_operator")

    if status == "rejected":
        record = {
            "action": action,
            "status": "rejected",
            "idempotency_key": idempotency_key,
            "decided_at": decided_at,
            "decided_by": decided_by,
        }
        return {
            "executed_actions": [record],
            "approval_status": "rejected",
            "messages": [
                {
                    "role": "assistant",
                    "content": "execute: proposal rejected by operator; NO side effect performed",
                }
            ],
        }

    # Approved (or edited): idempotent side effect; duplicate keys return the
    # prior result without re-executing.
    result = execute_side_effect(action, idempotency_key)
    already_recorded = any(
        rec.get("idempotency_key") == idempotency_key for rec in state.get("executed_actions") or []
    )
    if already_recorded:
        return {
            "messages": [
                {
                    "role": "assistant",
                    "content": "execute: duplicate idempotency key; prior result returned, "
                    "no new audit entry",
                }
            ]
        }
    record = {
        "action": action,
        "status": "executed",
        "result": result,
        "idempotency_key": idempotency_key,
        "decided_at": decided_at,
        "decided_by": decided_by,
    }
    return {
        "executed_actions": [record],
        "approval_status": "approved",
        "messages": [
            {
                "role": "assistant",
                "content": f"execute: side effect executed (ref={result.get('reference')}, "
                f"key={idempotency_key[:12]})",
            }
        ],
    }
