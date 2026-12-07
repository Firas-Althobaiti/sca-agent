"""Integration: approvals router over a sqlite checkpointer (Phase 3).

A thread paused at the HITL gate appears in ``GET /approvals/pending``;
``POST /approvals/{thread_id}/resume`` moves it to approved/rejected and removes
it from the pending list.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from sca.api.app import create_app
from sca.config import get_settings

UNDER_STOCK: dict[str, Any] = {
    "columns": ["sku", "days_of_cover", "at_risk"],
    "index": [0],
    "data": [["SKU-X", 5.0, True]],
}

# development-mode stand-in identity (SCA_ENV defaults to "development")
DEV_HEADERS = {"X-Dev-Approver": "ops@example.com:supply_chain_manager"}


@pytest.fixture
def isolated_env(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("SCA_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setenv("SCA_SIDE_EFFECT_SQLITE_PATH", str(tmp_path / "side_effects.db"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _drive_to_pause(app: Any, thread_id: str) -> None:
    async def _drive() -> None:
        cfg = {"configurable": {"thread_id": thread_id}}
        result = await app.state.graph.ainvoke(
            {"thread_id": thread_id, "inventory_snapshot": UNDER_STOCK, "next_node": "responder"},
            cfg,
        )
        assert "__interrupt__" in result
        assert result["pending_actions"]

    return _drive  # async callable for client.portal.call(...)


def test_paused_thread_appears_in_pending_and_approved_resume_clears_it(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())  # checkpointer built in the app lifespan
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-router"))

        resp = client.get("/approvals/pending", headers=DEV_HEADERS)
        assert resp.status_code == 200
        items = resp.json()
        matching = [i for i in items if i["thread_id"] == "t-router"]
        assert len(matching) == 1
        item = matching[0]
        assert item["approval_status"] in (None, "pending")
        assert item["proposed_action"]["action_type"] in {
            "switch_supplier",
            "create_purchase_order",
            "adjust_safety_stock",
        }
        assert item["interrupts"], "interrupt payload shape must be returned"
        assert item["interrupts"][0]["proposed_action"] == item["proposed_action"]

        resp = client.post(
            "/approvals/t-router/resume", json={"status": "approved"}, headers=DEV_HEADERS
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["thread_id"] == "t-router"
        assert body["approval_status"] == "approved"
        assert body["executed_actions"]
        assert body["executed_actions"][-1]["status"] == "executed"
        assert body["executed_actions"][-1]["idempotency_key"]

        resp = client.get("/approvals/pending", headers=DEV_HEADERS)
        assert resp.status_code == 200
        assert all(i["thread_id"] != "t-router" for i in resp.json())


def test_rejected_resume_moves_state_to_rejected_and_clears_pending(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-reject"))

        resp = client.get("/approvals/pending", headers=DEV_HEADERS)
        assert any(i["thread_id"] == "t-reject" for i in resp.json())

        resp = client.post(
            "/approvals/t-reject/resume", json={"status": "rejected"}, headers=DEV_HEADERS
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["approval_status"] == "rejected"
        assert body["executed_actions"][-1]["status"] == "rejected"

        resp = client.get("/approvals/pending", headers=DEV_HEADERS)
        assert all(i["thread_id"] != "t-reject" for i in resp.json())


def test_pending_empty_when_nothing_paused(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        resp = client.get("/approvals/pending", headers=DEV_HEADERS)
        assert resp.status_code == 200
        assert resp.json() == []
