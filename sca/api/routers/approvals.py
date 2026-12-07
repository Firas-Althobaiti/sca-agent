"""Approvals router: list paused HITL threads and resume them (Phase 3).

Phase 6 pilot blocker fix: every endpoint now requires authentication via
:func:`sca.api.deps.get_current_approver` (401 when missing/invalid).

- ``GET /approvals/pending`` returns only threads whose pending action's
  ``required_role`` matches the caller's role.
- ``POST /approvals/{thread_id}/resume`` returns 403 when the caller's role
  does not match the thread's ``required_role``; the resume payload carries
  the TOKEN identity (``approver=<email>``) so ``decided_by`` is stamped from
  the token — never from the request body or ``user_context``.

The interrupt payload shape (``proposed_action`` + raw ``interrupt()``
payloads) is unchanged.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from langgraph.types import Command
from pydantic import BaseModel, Field

from sca.api.deps import Approver, get_current_approver

__all__ = ["ResumeBody", "router"]

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ResumeBody(BaseModel):
    """HITL resume payload accepted by ``POST /approvals/{thread_id}/resume``."""

    status: Literal["approved", "rejected", "edited"] = Field(
        description="Operator decision for the pending action"
    )
    edits: dict[str, Any] | None = Field(
        default=None, description="Action edits when status='edited'"
    )


async def _ensure_setup(request: Request) -> Any:
    """Return the app checkpointer, running its async ``setup()`` once if present."""
    checkpointer = request.app.state.checkpointer
    setup = getattr(checkpointer, "setup", None)
    if setup is not None:
        await setup()
    return checkpointer


def _interrupt_payloads(pending_writes: list[tuple[Any, ...]]) -> list[Any]:
    """Extract ``interrupt()`` payloads from a checkpoint tuple's pending writes."""
    payloads: list[Any] = []
    for write in pending_writes:
        if len(write) < 3 or write[1] != "__interrupt__":
            continue
        value = write[2]
        items = value if isinstance(value, list) else [value]
        for item in items:
            payloads.append(getattr(item, "value", item))
    return payloads


@router.get("/pending")
async def list_pending_approvals(
    request: Request, approver: Approver = Depends(get_current_approver)
) -> list[dict[str, Any]]:
    """Threads awaiting a HITL decision that the caller's role may decide."""
    checkpointer = await _ensure_setup(request)
    latest: dict[str, Any] = {}
    async for tup in checkpointer.alist(None):
        thread_id = str(tup.config.get("configurable", {}).get("thread_id", ""))
        current = latest.get(thread_id)
        if current is None or str(tup.checkpoint.get("ts", "")) >= str(
            current.checkpoint.get("ts", "")
        ):
            latest[thread_id] = tup

    out: list[dict[str, Any]] = []
    for thread_id, tup in latest.items():
        channel_values = tup.checkpoint.get("channel_values", {})
        pending_actions = channel_values.get("pending_actions") or []
        approval_status = channel_values.get("approval_status")
        if not pending_actions or approval_status not in (None, "pending"):
            continue
        required_role = (pending_actions[-1] or {}).get("required_role")
        if required_role is not None and required_role != approver.role:
            continue  # role-scoped visibility: only the required role sees it
        out.append(
            {
                "thread_id": thread_id,
                "approval_status": approval_status,
                "proposed_action": pending_actions[-1],
                "interrupts": _interrupt_payloads(list(tup.pending_writes)),
            }
        )
    return out


@router.post("/{thread_id}/resume")
async def resume_approval(
    thread_id: str,
    body: ResumeBody,
    request: Request,
    approver: Approver = Depends(get_current_approver),
) -> dict[str, Any]:
    """Resume a paused thread with the authenticated operator's HITL decision."""
    await _ensure_setup(request)
    graph = request.app.state.graph
    config = {"configurable": {"thread_id": thread_id}}

    snapshot = await graph.aget_state(config)
    pending = list((snapshot.values or {}).get("pending_actions") or [])
    if not pending:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"thread {thread_id!r} has no pending HITL action",
        )
    required_role = (pending[-1] or {}).get("required_role")
    if required_role is not None and required_role != approver.role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"role {approver.role!r} may not decide this action "
                f"(requires {required_role!r})"
            ),
        )

    # decided_by comes from the token identity only — never the request body
    # or client-supplied user_context (hitl_gate stamps it into state).
    result = await graph.ainvoke(
        Command(
            resume={
                "status": body.status,
                "edits": body.edits,
                "approver": approver.email,
            }
        ),
        config,
    )
    return {
        "thread_id": thread_id,
        "approval_status": result.get("approval_status"),
        "pending_actions": result.get("pending_actions", []),
        "executed_actions": result.get("executed_actions", []),
    }
