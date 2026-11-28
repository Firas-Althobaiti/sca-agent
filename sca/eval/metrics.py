"""Evaluation metrics for sca-agent (blueprint §8.10) — pure, deterministic functions.

Every metric is computed offline against the fixture-seeded gold datasets in
``sca/eval/gold/`` and the mock backend — no LLM, no network. Graph-driving
metrics expose an ``async`` core plus a sync wrapper (``asyncio.run``); the sync
wrappers must be called from a sync context. Savers created inside the async
cores are closed before returning so the process exits cleanly.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TypeVar, cast

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from sca.clients import get_backend
from sca.config import Settings, get_checkpointer, get_settings
from sca.graphs.top_level import route_after_hitl
from sca.guardrails.rules import days_of_cover, split_rows
from sca.nodes.execute import execute_node
from sca.nodes.hitl_gate import hitl_gate_node
from sca.schemas.state import SCAState

__all__ = [
    "GOLD_DIR",
    "hitl_precision",
    "hitl_recall",
    "idempotency_pass",
    "load_cases",
    "routing_accuracy",
    "sanctions_recall",
    "sanctions_recall_async",
    "stockout_detection_f1",
    "view_compression_ratio",
]

GOLD_DIR = Path(__file__).resolve().parent / "gold"

_T = TypeVar("_T")


def load_cases(name: str) -> list[dict[str, Any]]:
    """Load ``sca/eval/gold/<name>.jsonl`` (one JSON object per line; README filenames)."""
    path = GOLD_DIR / f"{name}.jsonl"
    cases: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


async def _with_sqlite_saver(fn: Callable[[Any], Awaitable[_T]]) -> _T:
    """Run ``fn(saver)`` with a throwaway sqlite checkpointer, closing it after."""
    tmp = tempfile.mkdtemp(prefix="sca-eval-")
    settings = Settings(
        sca_checkpointer="sqlite",
        sca_checkpoint_sqlite_path=str(Path(tmp) / "checkpoints.db"),
    )
    saver = await get_checkpointer(settings)
    try:
        return await fn(saver)
    finally:
        conn = getattr(saver, "conn", None)
        if conn is not None:
            await conn.close()


async def _responder(state: SCAState) -> dict[str, Any]:
    return {"messages": [{"role": "assistant", "content": "responder: eval done"}]}


def _gate_execute_graph() -> StateGraph[SCAState]:
    """Mini graph hitl_gate -> execute -> responder (production conditional edge)."""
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
    return graph


async def _node_sequence(
    graph: Any, inp: dict[str, Any], cfg: dict[str, Any]
) -> tuple[list[str], bool]:
    """Run the graph, auto-approving any HITL pause; return (node sequence, paused)."""
    seq: list[str] = []
    async for chunk in graph.astream(inp, cfg, stream_mode="updates"):
        for key in chunk:
            if key != "__interrupt__":
                seq.append(str(key))
    snapshot = await graph.aget_state(cfg)
    paused = bool(snapshot.next)
    if paused:
        async for chunk in graph.astream(
            Command(resume={"status": "approved"}), cfg, stream_mode="updates"
        ):
            for key in chunk:
                if key != "__interrupt__":
                    seq.append(str(key))
    return seq, paused


# --- routing -----------------------------------------------------------------


async def _routing_accuracy_async(cases: list[dict[str, Any]], compiled_graph: Any) -> float:
    if not cases:
        return 0.0
    correct = 0
    for case in cases:
        cfg = {"configurable": {"thread_id": f"eval-routing-{case['case_id']}"}}
        seq, paused = await _node_sequence(compiled_graph, case["input"], cfg)
        expect = case["expect"]
        plan_before_responder = (
            "plan" in seq and "responder" in seq and seq.index("plan") < seq.index("responder")
        )
        terminal = seq[-1] if seq else None
        ok = (
            plan_before_responder == expect["plan_before_responder"]
            and terminal == expect["terminal_node"]
            and paused == expect["pauses_at_hitl"]
        )
        correct += 1 if ok else 0
    return correct / len(cases)


def routing_accuracy(cases: list[dict[str, Any]], compiled_graph: Any) -> float:
    """Fraction of gold routing cases where the node sequence contains ``plan``
    before ``responder`` and terminates at the expected node (auto-approving
    any HITL pause so the run reaches its terminal node)."""
    return asyncio.run(_routing_accuracy_async(cases, compiled_graph))


# --- HITL --------------------------------------------------------------------


async def _hitl_interrupted(case: dict[str, Any]) -> bool:
    async def _run(saver: Any) -> bool:
        graph = _gate_execute_graph().compile(checkpointer=saver)
        context = case.get("context", {})
        state: SCAState = {
            "thread_id": f"eval-hitl-{case['case_id']}",
            "user_context": {"tenant_id": "eval"},
            "supplier_df": {
                "columns": ["supplier", "share"],
                "index": [0],
                "data": [["EVAL SUPPLIER", context.get("supplier_share", 0.10)]],
            },
            "risk_level": context.get("risk_level", "low"),
            "pending_actions": [case["action"]],
        }
        cfg: RunnableConfig = {"configurable": {"thread_id": state["thread_id"]}}
        result = await graph.ainvoke(state, cfg)
        return "__interrupt__" in result

    return await _with_sqlite_saver(_run)


async def _hitl_scores_async(cases: list[dict[str, Any]]) -> dict[str, float]:
    actual = [await _hitl_interrupted(case) for case in cases]
    gold_positive = [i for i, case in enumerate(cases) if case["expect_interrupt"]]
    predicted = [i for i, a in enumerate(actual) if a]
    recall = (
        sum(1 for i in gold_positive if actual[i]) / len(gold_positive) if gold_positive else 0.0
    )
    precision = (
        sum(1 for i in predicted if cases[i]["expect_interrupt"]) / len(predicted)
        if predicted
        else 0.0
    )
    return {"hitl_recall": recall, "hitl_precision": precision}


def hitl_recall(cases: list[dict[str, Any]]) -> float:
    """Fraction of gold side-effect actions (expect_interrupt=true) that actually interrupt."""
    return asyncio.run(_hitl_scores_async(cases))["hitl_recall"]


def hitl_precision(cases: list[dict[str, Any]]) -> float:
    """Fraction of actual interrupts that gold marks as required."""
    return asyncio.run(_hitl_scores_async(cases))["hitl_precision"]


# --- sanctions ---------------------------------------------------------------


async def sanctions_recall_async(cases: list[dict[str, Any]]) -> float:
    """Async core: fraction of gold sanctioned entities the screen flags."""
    backend = get_backend(get_settings())
    gold_positive = [case for case in cases if case["expect_matched"]]
    if not gold_positive:
        return 0.0
    flagged = 0
    for case in gold_positive:
        verdict = await backend.screen_sanctions(case["entity_name"], case["country"])
        if verdict.get("matched") is True:
            flagged += 1
    return flagged / len(gold_positive)


def sanctions_recall(cases: list[dict[str, Any]]) -> float:
    """Fraction of gold sanctioned entities (expect_matched=true) the screen flags."""
    return asyncio.run(sanctions_recall_async(cases))


# --- stockout ----------------------------------------------------------------


def _detected_at_risk_skus(inventory_snapshot: dict[str, Any], safety_days: int) -> set[str]:
    detected: set[str] = set()
    for row in split_rows(inventory_snapshot):
        if days_of_cover(row) < safety_days:
            detected.add(str(row.get("sku")))
    return detected


def _f1(detected: set[str], gold: set[str]) -> float:
    tp = len(detected & gold)
    if not detected and not gold:
        return 1.0
    if tp == 0:
        return 0.0
    precision = tp / len(detected)
    recall = tp / len(gold)
    return 2 * precision * recall / (precision + recall)


def stockout_detection_f1(cases: list[dict[str, Any]]) -> float:
    """Mean per-case F1 between detected exception SKUs and the gold set."""
    if not cases:
        return 0.0
    safety_days = get_settings().sca_safety_stock_days
    scores = []
    for case in cases:
        detected = _detected_at_risk_skus(case["input"]["inventory_snapshot"], safety_days)
        gold = {str(sku) for sku in case["expect"]["at_risk_skus"]}
        scores.append(_f1(detected, gold))
    return sum(scores) / len(scores)


# --- view compression (S-4) ----------------------------------------------------


def view_compression_ratio(state: dict[str, Any]) -> float:
    """``1 - char_count(reasoning_view) / char_count(full state)`` (char proxy, no tokenizer)."""
    full = json.dumps(state, sort_keys=True, default=str)
    view = json.dumps(state.get("reasoning_view", {}), sort_keys=True, default=str)
    if not full:
        return 0.0
    return 1.0 - len(view) / len(full)


# --- idempotency (hard gate) ---------------------------------------------------


async def _idempotency_pass_async() -> bool:
    async def _run(saver: Any) -> bool:
        graph = _gate_execute_graph().compile(checkpointer=saver)
        thread_id = f"eval-idem-{uuid.uuid4().hex[:8]}"
        action: dict[str, Any] = {
            "action_type": "switch_supplier",
            "reason": "eval idempotency probe",
            "impact_scope": "sourcing",
            "confidence": 0.9,
            "evidence_refs": ["eval"],
            "required_role": "supply_chain_manager",
        }
        state: SCAState = {
            "thread_id": thread_id,
            "user_context": {"tenant_id": "eval"},
            "supplier_df": {
                "columns": ["supplier", "share"],
                "index": [0],
                "data": [["EVAL SUPPLIER", 0.10]],
            },
            "risk_level": "low",
            "pending_actions": [action],
        }
        cfg: RunnableConfig = {"configurable": {"thread_id": thread_id}}
        resume_cmd: Command[Any] = Command(resume={"status": "approved"})
        r1 = await graph.ainvoke(cast("SCAState", dict(state)), cfg)
        if "__interrupt__" not in r1:
            return False
        r2 = await graph.ainvoke(resume_cmd, cfg)
        if len(r2.get("executed_actions", [])) != 1:
            return False
        # duplicate resume: same thread, same input -> same idempotency key
        r3 = await graph.ainvoke(cast("SCAState", dict(state)), cfg)
        if "__interrupt__" not in r3:
            return False
        r4 = await graph.ainvoke(resume_cmd, cfg)
        executed = r4.get("executed_actions", [])
        return len(executed) == 1 and executed[-1]["status"] == "executed"

    return await _with_sqlite_saver(_run)


def idempotency_pass() -> bool:
    """Synthetic duplicate-resume probe; True iff the audit trail has exactly one entry."""
    return asyncio.run(_idempotency_pass_async())
