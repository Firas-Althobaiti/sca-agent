"""Canonical LangGraph state for sca-agent (blueprint §8.3).

`SCAState` is the sole channel between nodes (blueprint §7): every node returns
a partial update of this TypedDict and LangGraph merges it. The module is
stdlib-only on purpose — invariant S-3 says pandas is optional and core graph
logic must import without it, so every ``*_df`` field is a plain dict using
pandas' ``orient="split"`` serialization (S-1), never a DataFrame.

Reducers: ``messages`` and ``disruption_signals`` (and ``pending_actions``) are
annotated ``Annotated[list, operator.add]`` (S-2) — append-only; nodes return
new lists and never mutate existing state. All other fields are
last-write-wins. ``total=False`` makes every key optional so any node can
return a partial update.

``reasoning_view`` is transient per-node scratch: it exists only between
supervisor boundaries, is never persisted to the checkpointer, and — per S-4 —
may hold aggregates/summaries only, never a full DataFrame.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, NotRequired, TypedDict

__all__ = ["SCAState"]


class SCAState(TypedDict, total=False):
    """Frozen Phase 0 state schema (blueprint §8.3).

    All keys are optional (``total=False``): nodes return partial updates and
    LangGraph merges them into the running state.
    """

    # --- run identity -----------------------------------------------------
    run_id: str
    """Unique id of this graph run (used for checkpointing and tracing)."""

    tenant_id: str
    """Tenant / company scope for all backend reads."""

    next_node: NotRequired[str]
    """Supervisor routing decision (stub value in Phase 1); read by the conditional edge."""

    # --- append-only channels (Annotated[list, operator.add]) -------------
    messages: Annotated[list[Any], operator.add]
    """Conversation/trace messages; append-only via ``operator.add``."""

    disruption_signals: Annotated[list[Any], operator.add]
    """Disruption signals collected from risk/freight feeds; S-2: ``operator.add`` reducer."""

    pending_actions: Annotated[list[dict[str, Any]], operator.add]
    """Proposed replenishment / supplier-switch / PO actions.

    SI-1: these are proposals only — nothing here is ever executed outside
    ``sca/nodes/execute.py`` with a matching recorded approval.
    """

    # --- data snapshots (split-orient dicts, never DataFrames — S-1/S-3) --
    inventory_df: dict[str, Any]
    """ERP inventory snapshot serialized with ``orient="split"``."""

    supplier_df: dict[str, Any]
    """Supplier master/exposure serialized with ``orient="split"`` (S-1)."""

    freight_df: dict[str, Any]
    """Freight/shipment events serialized with ``orient="split"``."""

    # --- raw backend records (Phase 2: written by the ingest subgraph) ------
    inventory_snapshot: list[dict[str, Any]]
    """Raw inventory records from the backend (each carries ``fetched_at``, B-1)."""

    freight_quotes: list[dict[str, Any]]
    """Raw freight quote records from the backend (each carries ``fetched_at``, B-1)."""

    data_freshness: list[dict[str, Any]]
    """One entry per source: ``{source, fetched_at, sla_met}`` (B-1 freshness ledger)."""

    risk_level: NotRequired[str]
    """Deterministic risk level written by the risk subgraph (never LLM-chosen)."""

    # --- analysis outputs (last-write-wins) --------------------------------
    risk_assessment: dict[str, Any]
    """Scored disruption-risk assessment produced by the risk subgraph."""

    approvals: dict[str, dict[str, Any]]
    """Human decisions from the HITL gate, keyed by action id (ADR-002)."""

    execution_receipts: list[dict[str, Any]]
    """Audit records written only by ``sca/nodes/execute.py`` after approval."""

    # --- transient scratch -------------------------------------------------
    reasoning_view: NotRequired[dict[str, Any]]
    """Transient per-node reasoning scratch.

    Cleared at supervisor boundaries and never persisted to the checkpointer.
    S-4: may contain aggregates/summaries only — never a full DataFrame.
    """
