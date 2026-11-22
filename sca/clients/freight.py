"""Live freight client — API key in the Authorization header (ADR-003)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from sca.config import Settings

__all__ = ["FreightClient"]


class FreightClient:
    """Async freight-quotes adapter; key from ``settings.sca_freight_api_key``."""

    def __init__(self, settings: Settings) -> None:
        self._base = settings.sca_freight_base_url.rstrip("/")
        self._api_key = settings.sca_freight_api_key or ""

    async def fetch_freight_quotes(self, origin: str, destination: str) -> list[dict[str, Any]]:
        """GET /quotes?origin=&destination=; records stamped with ``fetched_at`` (B-1)."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10.0) as client:
            resp = await client.get(
                "/quotes",
                params={"origin": origin, "destination": destination},
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            resp.raise_for_status()
            rows: list[dict[str, Any]] = resp.json()
        stamp = datetime.now(UTC).isoformat()
        return [{**row, "fetched_at": stamp} for row in rows]
