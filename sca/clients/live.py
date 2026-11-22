"""Live backend: composes the ERP / freight / sanctions clients (ADR-003)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import httpx

from sca.clients.erp import ErpClient
from sca.clients.freight import FreightClient
from sca.clients.sanctions import SanctionsClient
from sca.config import Settings

__all__ = ["LiveBackend"]


class LiveBackend:
    """`DataBackend` backed by real HTTP APIs (httpx + tenacity-worthy boundary)."""

    def __init__(self, settings: Settings) -> None:
        self._erp = ErpClient(settings)
        self._freight = FreightClient(settings)
        self._sanctions = SanctionsClient(settings)
        self._risk_base = settings.sca_risk_base_url.rstrip("/")

    async def fetch_inventory(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Delegate to ErpClient; records carry ``fetched_at`` (B-1)."""
        return await self._erp.fetch_inventory(as_of)

    async def fetch_suppliers(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """Delegate to ErpClient; records carry ``fetched_at`` (B-1)."""
        return await self._erp.fetch_suppliers(as_of)

    async def fetch_freight_quotes(self, origin: str, destination: str) -> list[dict[str, Any]]:
        """Delegate to FreightClient; records carry ``fetched_at`` (B-1)."""
        return await self._freight.fetch_freight_quotes(origin, destination)

    async def screen_sanctions(self, entity_name: str, country: str) -> dict[str, Any]:
        """Delegate to SanctionsClient; verdict includes ``fetched_at`` (B-1)."""
        return await self._sanctions.screen_sanctions(entity_name, country)

    async def fetch_risk_signals(self, regions: Iterable[str]) -> list[dict[str, Any]]:
        """GET {risk_base}/signals; each record stamped with ``fetched_at`` (B-1)."""
        async with httpx.AsyncClient(base_url=self._risk_base, timeout=10.0) as client:
            resp = await client.get("/signals", params={"regions": ",".join(regions)})
            resp.raise_for_status()
            rows: list[dict[str, Any]] = resp.json()
        stamp = datetime.now(UTC).isoformat()
        return [{**row, "fetched_at": stamp} for row in rows]
