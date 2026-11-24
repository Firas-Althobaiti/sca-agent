"""Approvals router: list paused HITL threads and resume them (Phase 3).

- ``GET /approvals/pending`` scans the checkpoint store for threads whose
  latest checkpoint still has a non-empty ``pending_actions`` with
  ``approval_status`` in ``{"pending", None}`` and returns the interrupt
  payload shape (``proposed_action`` + the raw ``interrupt()`` payloads stored
  in the checkpoint's pending writes).
- ``POST /approvals/{thread_id}/resume`` resumes the thread with
  ``Command(resume={"status": ..., "edits": ...})`` and returns the resulting
  ``approval_status`` / ``executed_actions`` summary.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from langgraph.types import Command
from pydantic import BaseModel, Field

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
async def list_pending_approvals(request: Request) -> list[dict[str, Any]]:
    """Threads whose latest checkpoint awaits a HITL decision."""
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
async def resume_approval(thread_id: str, body: ResumeBody, request: Request) -> dict[str, Any]:
    """Resume a paused thread with the operator's HITL decision."""
    await _ensure_setup(request)
    graph = request.app.state.graph
    config = {"configurable": {"thread_id": thread_id}}
    result = await graph.ainvoke(
        Command(resume={"status": body.status, "edits": body.edits}),
        config,
    )
    return {
        "thread_id": thread_id,
        "approval_status": result.get("approval_status"),
        "pending_actions": result.get("pending_actions", []),
        "executed_actions": result.get("executed_actions", []),
    }
