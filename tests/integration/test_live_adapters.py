"""Integration: live adapters with HTTP mocked at the boundary via respx (B-1)."""

from __future__ import annotations

import httpx
import respx

from sca.clients import DataBackend, LiveBackend, MockBackend, get_backend
from sca.clients.erp import ErpClient
from sca.clients.freight import FreightClient
from sca.clients.sanctions import SanctionsClient
from sca.config import Settings


def test_get_backend_factory() -> None:
    assert isinstance(get_backend(Settings(sca_backend="mock")), MockBackend)
    assert isinstance(get_backend(Settings(sca_backend="live")), LiveBackend)
    assert isinstance(get_backend(Settings()), DataBackend)  # runtime_checkable protocol


async def test_erp_client_returns_fetched_at() -> None:
    client = ErpClient(Settings(sca_erp_base_url="http://erp.test"))
    with respx.mock(base_url="http://erp.test") as router:
        router.get("/inventory").mock(
            return_value=httpx.Response(200, json=[{"sku": "SKU-1", "on_hand": 5}])
        )
        router.get("/suppliers").mock(
            return_value=httpx.Response(200, json=[{"supplier": "Acme", "share": 0.5}])
        )
        inventory = await client.fetch_inventory()
        suppliers = await client.fetch_suppliers()
    assert inventory[0]["sku"] == "SKU-1"
    assert "fetched_at" in inventory[0] and inventory[0]["fetched_at"]  # B-1
    assert "fetched_at" in suppliers[0]  # B-1


async def test_freight_client_sends_api_key_and_fetched_at() -> None:
    settings = Settings(sca_freight_base_url="http://freight.test", sca_freight_api_key="k-123")
    client = FreightClient(settings)
    with respx.mock(base_url="http://freight.test") as router:
        route = router.get("/quotes").mock(
            return_value=httpx.Response(200, json=[{"quote_id": "Q-1", "eta_days": 10}])
        )
        quotes = await client.fetch_freight_quotes("SHA", "LAX")
    assert quotes[0]["quote_id"] == "Q-1"
    assert "fetched_at" in quotes[0]  # B-1
    request = route.calls.last.request
    assert request.headers["authorization"] == "Bearer k-123"
    assert "origin=SHA" in str(request.url) and "destination=LAX" in str(request.url)


async def test_sanctions_client_verdict_shape_and_fetched_at() -> None:
    client = SanctionsClient(Settings(sca_sanctions_base_url="http://sanctions.test"))
    with respx.mock(base_url="http://sanctions.test") as router:
        router.get("/screen").mock(
            return_value=httpx.Response(
                200, json={"matched": True, "score": 0.97, "matched_entity": "Delta Metals (SDN)"}
            )
        )
        verdict = await client.screen_sanctions("Delta Metals", "CN")
    assert verdict["matched"] is True
    assert verdict["score"] == 0.97
    assert verdict["matched_entity"] == "Delta Metals (SDN)"
    assert verdict["fetched_at"]  # B-1
