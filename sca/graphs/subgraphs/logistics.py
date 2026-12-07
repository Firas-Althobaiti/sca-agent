"""Logistics subgraph: freight-quote aggregation and route-delay summary (no LLM call).

Uses ``build_reasoning_view(state, "logistics")`` (S-4 slice). A quote counts
as delayed when ``eta_variance_days >= 3.0``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sca.schemas.state import SCAState
from sca.state.view_builder import build_reasoning_view

__all__ = ["build_logistics_subgraph", "logistics_node"]

_DELAY_VARIANCE_DAYS = 3.0


async def logistics_node(state: SCAState) -> dict[str, Any]:
    """Aggregate freight quotes and write the route-delay summary."""
    quotes = state.get("freight_quotes", [])
    delayed = [q for q in quotes if _variance(q) >= _DELAY_VARIANCE_DAYS]
    lanes = sorted({f"{q.get('origin')}->{q.get('destination')}" for q in quotes})
    avg_variance = round(sum(_variance(q) for q in quotes) / len(quotes), 2) if quotes else 0.0
    summary = (
        f"logistics: {len(quotes)} quotes, {len(delayed)} delayed "
        f"(avg eta variance {avg_variance}d), lanes: {', '.join(lanes) or 'none'}"
    )
    view = build_reasoning_view(state, "logistics")
    return {
        "reasoning_view": view,
        "messages": [{"role": "assistant", "content": summary}],
    }


def _variance(quote: dict[str, Any]) -> float:
    try:
        return float(quote.get("eta_variance_days", 0.0))
    except (TypeError, ValueError):
        return 0.0


def build_logistics_subgraph() -> Callable[[SCAState], Awaitable[dict[str, Any]]]:
    """Return the logistics node function (Phase 6: plain node, no compiled subgraph).

    Compiled single-node subgraphs sharing the parent ``SCAState`` re-applied
    the ``operator.add`` reducers at every boundary and multiplied the
    append-only channels; the top-level graph now registers plain node
    functions directly.
    """
    return logistics_node
