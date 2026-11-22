"""Backend protocol (ADR-003).

Every read-only adapter returns records that include ``fetched_at`` as an
ISO 8601 timestamp (invariant B-1). Nodes never call HTTP directly; they go
through a `DataBackend` obtained from `sca.clients.get_backend`.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol, runtime_checkable

__all__ = ["DataBackend"]


@runtime_checkable
class DataBackend(Protocol):
    """Read-only data backend protocol. Records always include ``fetched_at`` (B-1)."""

    async def fetch_inventory(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Return inventory records; each record includes ``fetched_at`` (ISO 8601)."""
        ...

    async def fetch_suppliers(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Return supplier records; each record includes ``fetched_at`` (ISO 8601)."""
        ...

    async def fetch_freight_quotes(self, origin: str, destination: str) -> list[dict[str, Any]]:
        """Return freight quotes for a lane; each includes ``fetched_at`` (ISO 8601)."""
        ...

    async def fetch_risk_signals(self, regions: Iterable[str]) -> list[dict[str, Any]]:
        """Return disruption-risk signals; each includes ``fetched_at`` (ISO 8601)."""
        ...

    async def screen_sanctions(self, entity_name: str, country: str) -> dict[str, Any]:
        """Screen an entity; returns ``{matched, score, matched_entity, fetched_at}``."""
        ...
