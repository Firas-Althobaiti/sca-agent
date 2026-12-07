"""Deterministic guardrail rules (pure functions).

C-1: any change to this module reruns the routing + trace suites. All inputs
are the already-serialized split-orient dicts from `SCAState` (S-1/S-3: no
pandas anywhere in core graph logic). Every ``check_*`` function returns True
when the guardrail is VIOLATED (fail-safe direction), so callers can route or
block on a True result.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

__all__ = [
    "RiskLevel",
    "available_units",
    "check_data_staleness",
    "check_safety_stock",
    "check_supplier_concentration",
    "compute_risk_level",
    "dedupe_signals",
    "days_of_cover",
    "slug",
    "split_rows",
]

RiskLevel = Literal["low", "medium", "high", "critical"]


def split_rows(frame: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert a split-orient serialized frame (S-1) into a list of row dicts."""
    columns = frame.get("columns", [])
    rows: list[dict[str, Any]] = []
    for record in frame.get("data", []):
        rows.append(dict(zip(columns, record, strict=False)))
    return rows


def slug(value: Any) -> str:
    """Upper-case slug: collapse whitespace, upper-case (e.g. 'Delta Metals' -> 'DELTA METALS')."""
    return " ".join(str(value).upper().split())


def dedupe_signals(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dedupe disruption signals by ``(source, severity, slugged affected_regions)``.

    The first occurrence wins and its ``raw_excerpt`` is preserved verbatim.
    Phase 6: this runs in the SINGLE writer of the ``disruption_signals``
    channel (ingest). Under the S-2 ``operator.add`` reducer, re-emitting the
    channel from any other node duplicates every signal, so no other node may
    return ``disruption_signals``.
    """
    seen: set[tuple[Any, Any, tuple[str, ...]]] = set()
    out: list[dict[str, Any]] = []
    for s in signals:
        regions = tuple(sorted(slug(r) for r in s.get("affected_regions", [])))
        key = (s.get("source"), s.get("severity"), regions)
        if key in seen:
            continue
        seen.add(key)
        out.append({**s, "affected_regions": list(regions)})
    return out


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def available_units(row: dict[str, Any]) -> float:
    """Sellable units: ``on_hand + in_transit - committed`` (Phase 2 formula)."""
    return (
        _as_float(row.get("on_hand"))
        + _as_float(row.get("in_transit"))
        - _as_float(row.get("committed"))
    )


def days_of_cover(row: dict[str, Any]) -> float:
    """Days of cover: ``available_units / daily_demand``.

    Uses the precomputed ``days_of_cover`` column when present, otherwise
    derives it from ``on_hand`` / ``in_transit`` / ``committed`` /
    ``daily_demand``. Returns ``inf`` when demand is zero (never under stock).
    """
    if "days_of_cover" in row:
        return _as_float(row.get("days_of_cover"))
    demand = _as_float(row.get("daily_demand"))
    if demand <= 0:
        return float("inf")
    return available_units(row) / demand


def check_safety_stock(inventory_snapshot: dict[str, Any], safety_days: int) -> bool:
    """True if any SKU is under safety stock (``days_of_cover < safety_days``).

    Accepts either a split-orient frame (S-1) or a raw snapshot list wrapped as
    ``{"columns": [...], "data": [...]}``; raw records are read through
    :func:`days_of_cover`.
    """
    return any(days_of_cover(row) < safety_days for row in split_rows(inventory_snapshot))


def check_supplier_concentration(supplier_df: dict[str, Any], threshold: float) -> bool:
    """True if any supplier's share >= ``threshold`` (concentration violation).

    Uses the ``share`` column when present, otherwise derives shares from the
    ``spend`` column. An empty frame is not a violation.
    """
    rows = split_rows(supplier_df)
    if not rows:
        return False
    if all("share" in row for row in rows):
        shares = [_as_float(row["share"]) for row in rows]
    else:
        spends = [_as_float(row.get("spend")) for row in rows]
        total = sum(spends)
        shares = [s / total if total > 0 else 0.0 for s in spends]
    return any(share >= threshold for share in shares)


def check_data_staleness(data_freshness: dict[str, Any], sla_minutes: int) -> bool:
    """True if the data is staler than the SLA (B-1 freshness check).

    Accepts ``{"fetched_at": <iso>, "now": <iso>}`` or ``{"age_minutes": n}``.
    Unknown freshness fails safe and returns True (treated as stale).
    """
    if "age_minutes" in data_freshness:
        return _as_float(data_freshness["age_minutes"]) > sla_minutes
    fetched = data_freshness.get("fetched_at")
    now = data_freshness.get("now")
    if isinstance(fetched, str) and isinstance(now, str):
        try:
            delta = datetime.fromisoformat(now) - datetime.fromisoformat(fetched)
        except ValueError:
            return True
        return delta.total_seconds() / 60.0 > sla_minutes
    return True


def compute_risk_level(signals: list[dict[str, Any]]) -> RiskLevel:
    """Deterministic risk level from signal severities (each expected 0..1).

    ``score = sum(severities)``. ``critical`` if any severity >= 0.9 or
    score >= 2.0; ``high`` if score >= 1.2; ``medium`` if score >= 0.5;
    otherwise ``low``.
    """
    severities = [_as_float(s.get("severity")) for s in signals]
    score = sum(severities)
    if any(s >= 0.9 for s in severities) or score >= 2.0:
        return "critical"
    if score >= 1.2:
        return "high"
    if score >= 0.5:
        return "medium"
    return "low"
