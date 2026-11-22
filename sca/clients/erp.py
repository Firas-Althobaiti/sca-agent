"""Live ERP client — httpx at the HTTP boundary only (ADR-003)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from sca.config import Settings

__all__ = ["ErpClient"]


def _stamp() -> str:
    """Call-time freshness stamp (B-1): every returned record carries ``fetched_at``."""
    return datetime.now(UTC).isoformat()


class ErpClient:
    """Async ERP adapter; base URL comes from ``settings.sca_erp_base_url``."""

    def __init__(self, settings: Settings) -> None:
        self._base = settings.sca_erp_base_url.rstrip("/")

    async def fetch_inventory(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """GET /inventory; each returned record is stamped with ``fetched_at`` (ISO 8601)."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10.0) as client:
            params = {"as_of": as_of} if as_of else None
            resp = await client.get("/inventory", params=params)
            resp.raise_for_status()
            rows: list[dict[str, Any]] = resp.json()
        stamp = _stamp()
        return [{**row, "fetched_at": stamp} for row in rows]

    async def fetch_suppliers(self, as_of: str | None = None) -> list[dict[str, Any]]:
        """GET /suppliers; each returned record is stamped with ``fetched_at`` (ISO 8601)."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10.0) as client:
            params = {"as_of": as_of} if as_of else None
            resp = await client.get("/suppliers", params=params)
            resp.raise_for_status()
            rows = resp.json()
        stamp = _stamp()
        return [{**row, "fetched_at": stamp} for row in rows]
