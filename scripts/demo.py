"""Offline end-to-end demo (``make demo``).

Runs the full top-level graph against the mock backend — no API keys and no
Postgres required (``MemorySaver``), completing in well under 30s. The
fixture inventory contains a safety-stock breach, so the run takes the forced
escalation path through the whole pipeline, pauses at the HITL gate, and is
then resumed with an approval (simulated operator).

Writes ``artifacts/demo_report.md`` and ``artifacts/demo_state.json``.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sca.graphs.top_level import build_invocation_config, build_top_level_graph
from sca.logging import get_logger
from sca.schemas.state import SCAState

__all__ = ["main"]

logger = get_logger(__name__)

ARTIFACT_DIR = Path("artifacts")


class _TraceCollector(BaseCallbackHandler):
    """Record the ordered node names visited during the run."""

    def __init__(self) -> None:
        self.nodes: list[str] = []

    def on_chain_start(self, serialized: dict[str, Any], inputs: Any, **kwargs: Any) -> None:
        name = kwargs.get("name") or (serialized or {}).get("name")
        if name and name != "LangGraph":
            self.nodes.append(str(name))


async def _run_demo() -> tuple[list[str], dict[str, Any], bool]:
    graph = build_top_level_graph(checkpointer=MemorySaver())
    state: SCAState = {
        "thread_id": "demo-run",
        "user_context": {"tenant_id": "demo"},
        "messages": [{"role": "user", "content": "Run the full supply-chain assessment demo."}],
    }
    cfg = build_invocation_config(state)
    collector = _TraceCollector()
    cfg["callbacks"] = [collector]

    started = time.monotonic()
    result = await graph.ainvoke(state, cfg)
    interrupted = "__interrupt__" in result
    if interrupted:
        logger.info("demo: HITL interrupt at the gate; resuming with approved (simulated operator)")
        result = await graph.ainvoke(Command(resume={"status": "approved"}), cfg)
    elapsed = time.monotonic() - started
    logger.info(f"demo: finished in {elapsed:.2f}s (interrupted={interrupted})")
    return collector.nodes, dict(result), interrupted


def _write_artifacts(nodes: list[str], state: dict[str, Any], interrupted: bool) -> None:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACT_DIR / "demo_state.json").write_text(
        json.dumps(state, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    pending = state.get("pending_actions", [])
    executed = state.get("executed_actions", [])
    lines = [
        "# SCA demo report",
        "",
        f"- HITL interrupt simulated: {interrupted}",
        f"- risk_level: {state.get('risk_level')}",
        f"- approval_status: {state.get('approval_status')}",
        f"- node sequence: {' -> '.join(nodes)}",
        f"- pending_actions: {len(pending)}",
        f"- executed_actions: {len(executed)}",
        "",
    ]
    if pending:
        lines += [
            "## Proposed action (proposal only — SI-1)",
            "",
            "```json",
            json.dumps(pending[-1], indent=2, default=str),
            "```",
            "",
        ]
    if executed:
        lines += [
            "## Audit record (written only by `sca/nodes/execute.py`)",
            "",
            "```json",
            json.dumps(executed[-1], indent=2, default=str),
            "```",
            "",
        ]
    (ARTIFACT_DIR / "demo_report.md").write_text("\n".join(lines), encoding="utf-8")
    logger.info("demo: wrote artifacts/demo_report.md and artifacts/demo_state.json")


def main() -> int:
    """Run the offline demo; returns 0 on success."""
    nodes, state, interrupted = asyncio.run(_run_demo())
    _write_artifacts(nodes, state, interrupted)
    if not interrupted:
        logger.warning("demo: expected a HITL interrupt on the fixture breach path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
