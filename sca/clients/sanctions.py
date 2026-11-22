"""Live sanctions-screening client (ADR-003)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from sca.config import Settings

__all__ = ["SanctionsClient"]


class SanctionsClient:
    """Async sanctions screening; base URL from ``settings.sca_sanctions_base_url``."""

    def __init__(self, settings: Settings) -> None:
        self._base = settings.sca_sanctions_base_url.rstrip("/")

    async def screen_sanctions(self, entity_name: str, country: str) -> dict[str, Any]:
        """GET /screen?entity=&country=; returns matched/score/matched_entity/fetched_at."""
        async with httpx.AsyncClient(base_url=self._base, timeout=10.0) as client:
            resp = await client.get(
                "/screen", params={"entity_name": entity_name, "country": country}
            )
            resp.raise_for_status()
            body: dict[str, Any] = resp.json()
        return {
            "matched": bool(body.get("matched", False)),
            "score": float(body.get("score", 0.0)),
            "matched_entity": body.get("matched_entity"),
            "fetched_at": datetime.now(UTC).isoformat(),
        }
