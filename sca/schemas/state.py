"""Canonical LangGraph state for sca-agent (blueprint §8.3).

`SCAState` is the sole channel between nodes (blueprint §7): every node returns
a partial update of this TypedDict and LangGraph merges it. The module is
stdlib-only on purpose — invariant S-3 says pandas is optional and core graph
logic must import without it, so the tabular fields are plain dicts using
pandas' ``orient="split"`` serialization (S-1), never DataFrames.

Reducers: ``messages``, ``disruption_signals``, ``pending_actions`` and
``executed_actions`` are annotated ``Annotated[list, operator.add]`` (S-2) —
append-only; nodes return new lists and never mutate existing state. All
other fields are last-write-wins. ``total=False`` makes every key optional so
any node can return a partial update.

``reasoning_view`` is transient per-node scratch: it exists only between
supervisor boundaries, is never persisted to the checkpointer, and — per S-4 —
may hold aggregates/summaries only, never a full DataFrame.

Field names were aligned to blueprint §8.3 in the Phase 2.5 reconciliation;
see HANDOFF.md (`## Phase 2.5 — Reconciliation`) for the full rename map.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, NotRequired, TypedDict

__all__ = ["ApprovalStatus", "RiskLevel", "SCAState"]

RiskLevel = Literal["low", "medium", "high", "critical"]
"""Deterministic disruption-risk levels (computed by ``guardrails.rules``)."""

ApprovalStatus = Literal["pending", "approved", "rejected", "edited"]
"""Single HITL decision for the pending action (ADR-002) — one value, not a list."""


class SCAState(TypedDict, total=False):
    """Canonical state schema (blueprint §8.3, Phase 2.5 names).

    All keys are optional (``total=False``): nodes return partial updates and
    LangGraph merges them into the running state.
    """

    # --- channels -----------------------------------------------------------
    messages: Annotated[list[Any], operator.add]
    """Conversation/trace messages; append-only via ``operator.add``."""

    disruption_signals: Annotated[list[dict[str, Any]], operator.add]
    """Disruption signals collected from risk/freight feeds; S-2: ``operator.add`` reducer."""

    pending_actions: Annotated[list[dict[str, Any]], operator.add]
    """Proposed replenishment / supplier-switch / PO actions.

    SI-1: these are proposals only — nothing here is ever executed outside
    ``sca/nodes/execute.py`` with a matching recorded approval. Consumers
    select ``pending_actions[-1]`` (Phase 1 Option B decision).
    """

    executed_actions: Annotated[list[dict[str, Any]], operator.add]
    """Audit records written only by ``sca/nodes/execute.py`` after approval."""

    # --- run identity / context ---------------------------------------------
    thread_id: str
    """Unique id of this graph run / thread (checkpointing, tracing)."""

    shipment_id: str | None
    """Optional shipment in focus for this run; ``None`` = portfolio-wide run."""

    user_context: dict[str, Any]
    """Caller-supplied context; tenant scope lives at ``user_context["tenant_id"]``."""

    # --- data snapshots ------------------------------------------------------
    supplier_df: dict[str, Any]
    """Supplier master/exposure serialized with ``orient="split"`` (S-1)."""

    inventory_snapshot: dict[str, Any]
    """ERP inventory snapshot serialized with ``orient="split"`` (S-1)."""

    freight_quotes: list[dict[str, Any]]
    """Freight quote records from the backend (each carries ``fetched_at``, B-1)."""

    data_freshness: dict[str, Any]
    """Per-source freshness ledger: ``{source: {"fetched_at": ..., "sla_met": ...}}`` (B-1)."""

    # --- analysis / gate outputs (last-write-wins) ---------------------------
    risk_level: RiskLevel
    """Deterministic risk level written by the risk subgraph (never LLM-chosen)."""

    approval_status: ApprovalStatus | None
    """Single HITL decision for the pending action (ADR-002) — one value, not a list."""

    # --- transient scratch ---------------------------------------------------
    reasoning_view: NotRequired[dict[str, Any]]
    """Transient per-node reasoning scratch.

    Cleared at supervisor boundaries and never persisted to the checkpointer.
    S-4: may contain aggregates/summaries only — never a full DataFrame.
    """

    next_node: NotRequired[str]
    """Supervisor routing decision; read by the conditional edge."""

    current_action_edits: NotRequired[dict[str, Any]]
    """HITL `edited` resume payload (Phase 3).

    Written only by ``hitl_gate`` when the operator resumes with
    ``{"status": "edited", "edits": {...}}``; ``execute`` deep-merges it into
    ``pending_actions[-1]`` before computing the idempotency key.
    """
