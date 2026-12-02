"""Tests for the frozen SCAState contract (blueprint §8.3)."""

from __future__ import annotations

import operator
import typing

import sca
from sca.schemas.state import SCAState

EXPECTED_FIELDS = {
    "messages",
    "disruption_signals",
    "pending_actions",
    "executed_actions",
    "thread_id",
    "shipment_id",
    "user_context",
    "supplier_df",
    "inventory_snapshot",
    "freight_quotes",
    "data_freshness",
    "risk_level",
    "approval_status",
    "current_action_edits",
    "reasoning_view",
    "next_node",
}


def _hints() -> dict[str, typing.Any]:
    return typing.get_type_hints(SCAState, include_extras=True)


def test_package_version() -> None:
    assert sca.__version__ == "1.0.0"


def test_field_set_is_frozen() -> None:
    assert set(SCAState.__annotations__) == EXPECTED_FIELDS


def test_state_is_total_false_so_partial_updates_are_valid() -> None:
    # Every key optional: nodes return partial updates (blueprint §8.3).
    assert SCAState() == {}
    assert set(SCAState.__required_keys__) == set()


def test_messages_and_disruption_signals_use_operator_add() -> None:
    # S-2: append-only reducers.
    hints = _hints()
    for field in ("messages", "disruption_signals", "pending_actions", "executed_actions"):
        args = typing.get_args(hints[field])
        assert any(a is operator.add for a in args[1:]), f"{field} lost its operator.add reducer"


def test_reasoning_view_is_transient_not_required() -> None:
    hints = _hints()
    assert "reasoning_view" in hints
    assert "reasoning_view" in SCAState.__optional_keys__


def test_node_partial_update_contract() -> None:
    # C-1: a node returns a dict that merges into state without clobbering others.
    state: SCAState = {"thread_id": "r-1", "user_context": {"tenant_id": "t-1"}}
    update: SCAState = {
        "messages": [{"role": "user", "content": "hi"}],
        "disruption_signals": [{"kind": "port_congestion", "severity": 0.7}],
    }
    state.update(update)
    assert state["thread_id"] == "r-1"
    assert state["user_context"] == {"tenant_id": "t-1"}
    assert state["messages"] == [{"role": "user", "content": "hi"}]
    assert state["disruption_signals"] == [{"kind": "port_congestion", "severity": 0.7}]
