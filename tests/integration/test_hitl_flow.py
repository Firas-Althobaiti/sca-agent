"""Integration: HITL flow — Tests A–D (Phase 3).

A: ``switch_supplier`` at confidence 0.9 interrupts (action-type trigger).
B: resume ``{"status":"edited","edits":{...}}`` -> ``execute`` receives the edited action.
C: duplicate resume (same thread, same idempotency key) executes exactly once.
D: rejection never calls ``execute_side_effect`` and records ``status="rejected"``.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

import sca.clients.side_effects as side_effects
import sca.nodes.execute as execute_module
from sca.config import get_settings
from sca.graphs.top_level import build_top_level_graph, route_after_hitl
from sca.nodes.execute import execute_node
from sca.nodes.hitl_gate import hitl_gate_node
from sca.schemas.state import SCAState

UNDER_STOCK: dict[str, Any] = {
    "columns": ["sku", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-X", 5.0, True]],
}
LOW_SHARE_SUPPLIER: dict[str, Any] = {
    "columns": ["supplier", "country", "share", "spend", "fetched_at"],
    "index": [0],
    "data": [["SMALL SUPPLIER", "US", 0.10, 100000.0, "2026-11-22T12:00:00+00:00"]],
}


def _proposal(confidence: float = 0.9, action_type: str = "switch_supplier") -> dict[str, Any]:
    return {
        "action_type": action_type,
        "reason": "test proposal",
        "impact_scope": "sourcing",
        "confidence": confidence,
        "evidence_refs": ["signal:SIG-1"],
        "required_role": "supply_chain_manager",
    }


def _seeded_state() -> SCAState:
    return {
        "thread_id": "t-hitl",
        "user_context": {"tenant_id": "acme"},
        "supplier_df": copy.deepcopy(LOW_SHARE_SUPPLIER),
        "risk_level": "low",
        "pending_actions": [_proposal()],
    }


async def _responder(state: SCAState) -> dict[str, Any]:
    return {"messages": [{"role": "assistant", "content": "responder: done"}]}


def _gate_graph() -> Any:
    """Minimal graph: just the HITL gate (for Test A)."""
    graph = StateGraph(SCAState)
    graph.add_node("hitl_gate", hitl_gate_node)
    graph.add_edge(START, "hitl_gate")
    graph.add_edge("hitl_gate", END)
    return graph.compile(checkpointer=MemorySaver())


def _gate_execute_graph() -> Any:
    """Gate + execute + responder with the production conditional edge (Tests B/C)."""
    graph = StateGraph(SCAState)
    graph.add_node("hitl_gate", hitl_gate_node)
    graph.add_node("execute", execute_node)
    graph.add_node("responder", _responder)
    graph.add_edge(START, "hitl_gate")
    graph.add_conditional_edges(
        "hitl_gate", route_after_hitl, {"execute": "execute", "responder": "responder"}
    )
    graph.add_edge("execute", "responder")
    graph.add_edge("responder", END)
    return graph.compile(checkpointer=MemorySaver())


@pytest.fixture
def isolated_side_effect_store(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Point the idempotency store at a tmp sqlite file for the test session."""
    monkeypatch.setenv("SCA_SIDE_EFFECT_SQLITE_PATH", str(tmp_path / "side_effects.db"))
    monkeypatch.setenv("SCA_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


async def test_A_switch_supplier_at_0_9_interrupts_on_action_type(
    isolated_side_effect_store: Any,
) -> None:
    graph = _gate_graph()
    cfg = {"configurable": {"thread_id": "t-A"}}
    state = _seeded_state()
    state["thread_id"] = "t-A"
    result = await graph.ainvoke(state, cfg)
    assert "__interrupt__" in result
    payload = result["__interrupt__"][0].value
    assert payload["proposed_action"]["action_type"] == "switch_supplier"
    assert payload["confidence"] == 0.9  # 0.9 >= floor 0.75: only the action type triggers
    assert payload["reason"] == "test proposal"
    assert payload["impact_scope"] == "sourcing"
    assert payload["evidence_refs"] == ["signal:SIG-1"]
    assert payload["required_role"] == "supply_chain_manager"


async def test_A2_non_side_effecting_action_auto_approves(isolated_side_effect_store: Any) -> None:
    graph = _gate_graph()
    cfg = {"configurable": {"thread_id": "t-A2"}}
    state = _seeded_state()
    state["thread_id"] = "t-A2"
    state["pending_actions"] = [_proposal(action_type="review_report")]
    result = await graph.ainvoke(state, cfg)
    assert "__interrupt__" not in result
    assert result["approval_status"] == "approved"


async def test_B_edited_resume_applies_edits_before_execution(
    monkeypatch: pytest.MonkeyPatch, isolated_side_effect_store: Any
) -> None:
    calls: list[dict[str, Any]] = []
    real = execute_module.execute_side_effect

    def spy(action: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        calls.append(dict(action))
        return real(action, idempotency_key)

    monkeypatch.setattr(execute_module, "execute_side_effect", spy)

    graph = _gate_execute_graph()
    cfg = {"configurable": {"thread_id": "t-B"}}
    state = _seeded_state()
    state["thread_id"] = "t-B"
    r1 = await graph.ainvoke(copy.deepcopy(state), cfg)
    assert "__interrupt__" in r1

    r2 = await graph.ainvoke(
        Command(
            resume={"status": "edited", "edits": {"quantity": 500, "supplier": "ALT SUPPLIER"}}
        ),
        cfg,
    )
    assert r2["approval_status"] == "approved"
    assert len(calls) == 1
    edited = calls[0]
    # deep-merge: edits applied, base keys preserved
    assert edited["quantity"] == 500
    assert edited["supplier"] == "ALT SUPPLIER"
    assert edited["action_type"] == "switch_supplier"
    record = r2["executed_actions"][-1]
    assert record["status"] == "executed"
    assert record["action"]["quantity"] == 500


async def test_C_duplicate_resume_executes_exactly_once(
    monkeypatch: pytest.MonkeyPatch, isolated_side_effect_store: Any
) -> None:
    perform_calls: list[str] = []
    real_perform = side_effects._perform_side_effect

    def counting_perform(action: dict[str, Any], key: str, backend: str) -> dict[str, Any]:
        perform_calls.append(key)
        return real_perform(action, key, backend)

    monkeypatch.setattr(side_effects, "_perform_side_effect", counting_perform)

    es_calls: list[tuple[str, dict[str, Any]]] = []
    real_es = execute_module.execute_side_effect

    def spy_es(action: dict[str, Any], key: str) -> dict[str, Any]:
        result = real_es(action, key)
        es_calls.append((key, result))
        return result

    monkeypatch.setattr(execute_module, "execute_side_effect", spy_es)

    graph = _gate_execute_graph()
    cfg = {"configurable": {"thread_id": "t-C"}}
    state = _seeded_state()
    state["thread_id"] = "t-C"

    r1 = await graph.ainvoke(copy.deepcopy(state), cfg)
    assert "__interrupt__" in r1
    r2 = await graph.ainvoke(Command(resume={"status": "approved"}), cfg)
    assert len(r2["executed_actions"]) == 1
    assert r2["executed_actions"][-1]["status"] == "executed"

    # duplicate resume: same thread re-run with the same input -> identical
    # action -> identical idempotency key
    r3 = await graph.ainvoke(copy.deepcopy(state), cfg)
    assert "__interrupt__" in r3
    assert r3["pending_actions"][-1] == r1["pending_actions"][-1]
    r4 = await graph.ainvoke(Command(resume={"status": "approved"}), cfg)

    assert len(r4["executed_actions"]) == 1  # exactly one audit entry
    assert len(es_calls) == 2  # execute_side_effect called twice...
    assert es_calls[0][0] == es_calls[1][0]  # ...with the same idempotency key
    assert es_calls[1][1] == es_calls[0][1]  # second call returns the prior result
    assert len(perform_calls) == 1  # but the side effect itself ran exactly once


async def test_D_rejection_records_without_side_effect(
    monkeypatch: pytest.MonkeyPatch, isolated_side_effect_store: Any
) -> None:
    def forbidden(action: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        raise AssertionError("execute_side_effect must NOT be called on rejection")

    monkeypatch.setattr(execute_module, "execute_side_effect", forbidden)

    graph = build_top_level_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t-D"}}
    r1 = await graph.ainvoke(
        {"thread_id": "t-D", "inventory_snapshot": UNDER_STOCK, "next_node": "responder"}, cfg
    )
    assert "__interrupt__" in r1
    assert r1["pending_actions"]  # safety-stock breach produced a proposal

    r2 = await graph.ainvoke(Command(resume={"status": "rejected"}), cfg)
    assert r2["approval_status"] == "rejected"
    assert r2["executed_actions"][-1]["status"] == "rejected"
    assert r2["executed_actions"][-1]["action"]["action_type"] in {
        "switch_supplier",
        "create_purchase_order",
        "adjust_safety_stock",
    }
    contents = [str(m.get("content")) for m in r2["messages"]]
    assert any(c.startswith("responder:") for c in contents)
