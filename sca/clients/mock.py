"""Mock backend: deterministic JSON fixtures from ``sca/clients/fixtures/`` (ADR-003).

Every returned record includes ``fetched_at`` (ISO 8601) — the fixtures carry
it, and anything derived at call time stamps ``datetime.now(UTC)`` (B-1).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__all__ = ["MockBackend"]


class MockBackend:
    """Fixture-backed `DataBackend` for offline demos, tests, and eval."""

    def __init__(self, fixture_dir: Path) -> None:
        self._dir = fixture_dir
        self._cache: dict[str, list[dict[str, Any]]] = {}

    def _load(self, name: str) -> list[dict[str, Any]]:
        if name not in self._cache:
            path = self._dir / f"{name}.json"
            self._cache[name] = json.loads(path.read_text(encoding="utf-8"))
        return self._cache[name]

    async def fetch_inventory(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Return all inventory fixture records (each includes ``fetched_at``)."""
        return [dict(r) for r in self._load("inventory")]

    async def fetch_suppliers(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Return all supplier fixture records (each includes ``fetched_at``)."""
        return [dict(r) for r in self._load("suppliers")]

    async def fetch_freight_quotes(self, origin: str, destination: str) -> list[dict[str, Any]]:
        """Return freight quotes for the lane ("ANY" matches everything)."""
        quotes = self._load("freight_quotes")
        if origin.upper() in {"ANY", "*"} and destination.upper() in {"ANY", "*"}:
            return [dict(q) for q in quotes]
        return [
            dict(q)
            for q in quotes
            if q.get("origin", "").upper() == origin.upper()
            and q.get("destination", "").upper() == destination.upper()
        ]

    async def fetch_risk_signals(self, regions: Iterable[str]) -> list[dict[str, Any]]:
        """Return risk signals; empty ``regions`` returns all (B-1: fetched_at included)."""
        signals = self._load("risk_signals")
        wanted = {r.upper() for r in regions}
        if not wanted:
            return [dict(s) for s in signals]
        return [
            dict(s) for s in signals if wanted & {r.upper() for r in s.get("affected_regions", [])}
        ]

    async def screen_sanctions(self, entity_name: str, country: str) -> dict[str, Any]:
        """Screen against fixture cases — ENTITY-SCOPED, country-agnostic.

        Phase 5 Step 0b: a sanctions designation is scoped to the entity, not
        the location, so matching is on the normalized entity name only
        (case-insensitive, whitespace-collapsed); ``country`` is accepted for
        the `DataBackend` protocol but does not filter matches.
        """
        del country  # entity-scoped matching: country never gates a designation
        wanted = " ".join(entity_name.split()).upper()
        cases = self._load("sanctions")
        for case in cases:
            if " ".join(str(case.get("entity_name", "")).split()).upper() != wanted:
                continue
            return {
                "matched": bool(case.get("matched", False)),
                "score": float(case.get("score", 0.0)),
                "matched_entity": case.get("matched_entity"),
                "fetched_at": case.get("fetched_at") or datetime.now(UTC).isoformat(),
            }
        return {
            "matched": False,
            "score": 0.0,
            "matched_entity": None,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
