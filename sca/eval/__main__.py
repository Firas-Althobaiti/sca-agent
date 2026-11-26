"""Entry point for `python -m sca.eval`.

Runs the evaluation suite against the gold datasets in ``sca/eval/gold/``.
Returns exit code 0 when all hard-fail targets are met, 1 otherwise.

All metrics in ``sca.eval.metrics`` are sync functions that internally wrap
async work (including their own saver lifecycle via ``_with_sqlite_saver``).
This module therefore stays sync and only provides the one input the metrics
cannot build themselves: a compiled graph for ``routing_accuracy``. That graph
uses ``MemorySaver`` — eval does not test durability; the dedicated
checkpointer tests do.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table

from sca.eval.metrics import (
    hitl_precision,
    hitl_recall,
    idempotency_pass,
    load_cases,
    routing_accuracy,
    sanctions_recall,
    stockout_detection_f1,
    view_compression_ratio,
)

ARTIFACT_DIR = Path("artifacts")

# (target_value, hard_fail). hard_fail=True → exit 1 on miss.
TARGETS: dict[str, tuple[float | None, bool]] = {
    "routing_accuracy": (None, False),  # report-only until Phase 5 fixes supervisor stub
    "hitl_recall": (1.00, True),
    "hitl_precision": (0.90, True),
    "sanctions_recall": (1.00, True),
    "stockout_detection_f1": (0.95, True),
    "view_compression_ratio": (0.80, False),  # report-only
    "idempotency_pass": (1.00, True),
}


def _compute_metrics() -> dict[str, float]:
    from langgraph.checkpoint.memory import MemorySaver

    from sca.graphs.top_level import build_top_level_graph

    graph = build_top_level_graph(checkpointer=MemorySaver())

    cases: dict[str, list[dict[str, Any]]] = {
        "routing": load_cases("routing"),
        "hitl": load_cases("hitl"),
        "sanctions": load_cases("sanctions"),
        "stockout": load_cases("stockout"),
    }

    results: dict[str, float] = {
        "routing_accuracy": float(routing_accuracy(cases["routing"], graph)),
        "hitl_recall": float(hitl_recall(cases["hitl"])),
        "hitl_precision": float(hitl_precision(cases["hitl"])),
        "sanctions_recall": float(sanctions_recall(cases["sanctions"])),
        "stockout_detection_f1": float(stockout_detection_f1(cases["stockout"])),
        "idempotency_pass": 1.0 if idempotency_pass() else 0.0,
    }

    sample_state_path = ARTIFACT_DIR / "demo_state.json"
    if sample_state_path.exists():
        sample_state = json.loads(sample_state_path.read_text(encoding="utf-8"))
        results["view_compression_ratio"] = float(view_compression_ratio(sample_state))

    return results


def _render(results: dict[str, float], console: Console) -> int:
    console.print(
        "[dim]Note: routing_accuracy is report-only until Phase 5 — current "
        "supervisor stub does not route through plan.[/dim]"
    )
    table = Table(title="SCA Evaluation")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")
    table.add_column("Target", justify="right")
    table.add_column("Status", justify="center")

    hard_failures = 0
    rows: list[tuple[str, float, float | None, bool, str]] = []

    for name, value in results.items():
        target, hard_fail = TARGETS.get(name, (None, False))
        if target is None:
            status, target_str = "—", "—"
        elif value >= target:
            status, target_str = "[green]PASS[/green]", f"{target:.2f}"
        elif hard_fail:
            status, target_str = "[red]FAIL[/red]", f"{target:.2f}"
            hard_failures += 1
        else:
            status, target_str = "[yellow]WARN[/yellow]", f"{target:.2f}"
        table.add_row(name, f"{value:.3f}", target_str, status)
        rows.append(
            (
                name,
                value,
                target,
                hard_fail,
                status.split("]")[1].split("[")[0] if "]" in status else "—",
            )
        )

    console.print(table)

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = ARTIFACT_DIR / "eval_report.md"
    lines = [
        "# SCA Evaluation Report",
        "",
        "| Metric | Value | Target | Status |",
        "|---|---|---|---|",
    ]
    for name, value, target, _hard_fail, status in rows:
        target_str = "—" if target is None else f"{target:.2f}"
        lines.append(f"| {name} | {value:.3f} | {target_str} | {status} |")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    console.print(f"\nReport written to [bold]{report_path}[/bold]")

    return 0 if hard_failures == 0 else 1


def run_eval(live: bool = False) -> int:
    """Run the full evaluation suite. Returns 0 on all-pass, 1 otherwise."""
    del live  # reserved — harness always uses mock backend
    console = Console()
    return _render(_compute_metrics(), console)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sca.eval", description="Run the SCA evaluation suite.")
    parser.add_argument("--live", action="store_true", help="Run against live adapters (reserved).")
    args = parser.parse_args(argv)
    return run_eval(live=args.live)


if __name__ == "__main__":
    sys.exit(main())
