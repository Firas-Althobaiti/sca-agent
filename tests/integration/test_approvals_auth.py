"""Integration: /approvals requires authentication and role match (Phase 6).

Pilot blocker: v1.0.0 let ANY unauthenticated caller approve side effects.
Now:
- no token -> 401 (both endpoints)
- invalid token -> 401
- role "viewer" on a switch_supplier thread (required_role
  "supply_chain_manager") -> 403 on resume, and the thread is hidden from
  GET /approvals/pending
- role "supply_chain_manager" -> 200, and executed_actions[-1]["decided_by"]
  equals the TOKEN identity (sub / dev-header email) — never the request
  body or a client-seeded user_context.approver
- development mode accepts X-Dev-Approver: <email>:<role>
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
CONCENTRATED: dict[str, Any] = {
    "columns": ["supplier", "country", "share"],
    "index": [0],
    "data": [["ACME SUPPLIES", "US", 0.55]],
}

MANAGER = {"X-Dev-Approver": "ops@example.com:supply_chain_manager"}
VIEWER = {"X-Dev-Approver": "viewer@example.com:viewer"}
BEARER = {"Authorization": "Bearer test-token"}


@pytest.fixture
def isolated_env(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("SCA_CHECKPOINT_SQLITE_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setenv("SCA_SIDE_EFFECT_SQLITE_PATH", str(tmp_path / "side_effects.db"))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _drive_to_pause(app: Any, thread_id: str, user_context: dict[str, Any] | None = None) -> Any:
    """Seed a switch_supplier pause (under-stock + 0.55 concentration)."""

    async def _drive() -> None:
        cfg = {"configurable": {"thread_id": thread_id}}
        result = await app.state.graph.ainvoke(
            {
                "thread_id": thread_id,
                "inventory_snapshot": UNDER_STOCK,
                "supplier_df": CONCENTRATED,
                "user_context": user_context or {"tenant_id": "acme"},
                "next_node": "responder",
            },
            cfg,
        )
        assert "__interrupt__" in result
        assert result["pending_actions"][-1]["action_type"] == "switch_supplier"
        assert result["pending_actions"][-1]["required_role"] == "supply_chain_manager"

    return _drive


def test_missing_token_returns_401(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-401"))
        assert client.get("/approvals/pending").status_code == 401
        assert (
            client.post("/approvals/t-401/resume", json={"status": "approved"}).status_code == 401
        )
        # cleanup: leave no pending thread behind (CI shares one postgres store)
        resp = client.post("/approvals/t-401/resume", json={"status": "approved"}, headers=MANAGER)
        assert resp.status_code == 200


def test_invalid_token_returns_401(isolated_env: Any) -> None:
    # development env, bearer present but garbage -> OIDC validation fails -> 401
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-bad"))
        resp = client.get("/approvals/pending", headers={"Authorization": "Bearer not-a-jwt"})
        assert resp.status_code == 401
        resp = client.post(
            "/approvals/t-bad/resume",
            json={"status": "approved"},
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        assert resp.status_code == 401
        # cleanup: leave no pending thread behind (CI shares one postgres store)
        resp = client.post("/approvals/t-bad/resume", json={"status": "approved"}, headers=MANAGER)
        assert resp.status_code == 200


def test_viewer_role_gets_403_and_no_visibility(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-viewer"))
        resp = client.get("/approvals/pending", headers=VIEWER)
        assert resp.status_code == 200
        assert all(i["thread_id"] != "t-viewer" for i in resp.json())  # role-filtered
        resp = client.post(
            "/approvals/t-viewer/resume", json={"status": "approved"}, headers=VIEWER
        )
        assert resp.status_code == 403
        # cleanup: leave no pending thread behind (CI shares one postgres store)
        resp = client.post(
            "/approvals/t-viewer/resume", json={"status": "approved"}, headers=MANAGER
        )
        assert resp.status_code == 200


def test_manager_role_via_oidc_token_200_and_decided_by_from_token(
    isolated_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # simulate a validated OIDC token (JWKS check monkeypatched at the boundary)
    monkeypatch.setattr(
        "sca.api.deps.verify_oidc_token",
        lambda token, settings: {"sub": "manager@example.com", "role": "supply_chain_manager"},
    )
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-mgr"))
        resp = client.get("/approvals/pending", headers=BEARER)
        assert resp.status_code == 200
        assert any(i["thread_id"] == "t-mgr" for i in resp.json())
        resp = client.post("/approvals/t-mgr/resume", json={"status": "approved"}, headers=BEARER)
        assert resp.status_code == 200
        executed = resp.json()["executed_actions"]
        assert executed[-1]["status"] == "executed"
        assert executed[-1]["decided_by"] == "manager@example.com"


def test_dev_header_accepted_in_development(isolated_env: Any) -> None:
    app = create_app(settings=get_settings())  # SCA_ENV defaults to development
    with TestClient(app) as client:
        client.portal.call(_drive_to_pause(app, "t-dev"))
        resp = client.post("/approvals/t-dev/resume", json={"status": "approved"}, headers=MANAGER)
        assert resp.status_code == 200
        assert resp.json()["executed_actions"][-1]["decided_by"] == "ops@example.com"


def test_decided_by_never_from_client_user_context(isolated_env: Any) -> None:
    # a client-seeded user_context.approver must be overridden by the token
    app = create_app(settings=get_settings())
    with TestClient(app) as client:
        client.portal.call(
            _drive_to_pause(app, "t-spoof", user_context={"approver": "attacker@evil.example"})
        )
        resp = client.post(
            "/approvals/t-spoof/resume", json={"status": "approved"}, headers=MANAGER
        )
        assert resp.status_code == 200
        assert resp.json()["executed_actions"][-1]["decided_by"] == "ops@example.com"
