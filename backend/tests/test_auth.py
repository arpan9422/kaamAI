"""Sign-in and access rules: who you are, which store, what your position allows."""

from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.auth import hash_pin, make_token, verify_pin
from app.config import get_settings
from app.main import app
from tests.conftest import as_user

RAMESH, SUNITA, ANIL, KAVITA, MEERA, RAJU = 1, 2, 3, 4, 5, 6


@pytest.fixture
async def anon():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


def test_pin_hashing():
    h = hash_pin("1111")
    assert h != "1111" and verify_pin("1111", h) and not verify_pin("1112", h) and not verify_pin("1111", None)


async def test_login_with_store_code_and_pin(anon):
    r = await anon.post("/api/auth/login", json={"store_code": "pune01", "login_id": "Anil", "pin": "9999"})
    assert r.status_code == 200
    user = r.json()["user"]
    assert user["id"] == ANIL and user["store_id"] == 1 and user["is_owner"] and user["role"] == "owner"
    me = await anon.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["position"] == "Owner" and me.json()["store_name"] == "KaamAI Demo Warehouse"


async def test_login_without_code_when_the_id_is_unique(anon):
    r = await anon.post("/api/auth/login", json={"login_id": "raju", "pin": "3333"})
    assert r.status_code == 200 and r.json()["user"]["store_id"] == 2


async def test_pin_only_works_in_its_own_store(anon):
    # Raju's PIN is for Nashik; the Pune code with his ID and PIN fails.
    r = await anon.post("/api/auth/login", json={"store_code": "PUNE01", "login_id": "raju", "pin": "3333"})
    assert r.status_code == 401


async def test_wrong_pin_and_unknown_user_look_the_same(anon):
    a = await anon.post("/api/auth/login", json={"store_code": "PUNE01", "login_id": "anil", "pin": "0000"})
    b = await anon.post("/api/auth/login", json={"store_code": "PUNE01", "login_id": "nobody", "pin": "9999"})
    c = await anon.post("/api/auth/login", json={"store_code": "NOPE99", "login_id": "anil", "pin": "9999"})
    assert a.status_code == b.status_code == c.status_code == 401 and a.json() == b.json() == c.json()


async def test_everything_needs_sign_in(anon):
    assert (await anon.get("/api/health")).status_code == 200
    for path in ["/api/inventory", "/api/shipments", "/api/approvals", "/api/pnl", "/api/team", "/api/store"]:
        assert (await anon.get(path)).status_code == 401, path
    assert (await anon.post("/api/ui/tool", json={"tool": "check_stock", "args": {}})).status_code == 401


async def test_bad_and_expired_tokens(anon):
    forged = jwt.encode({"sub": "3", "st": 1}, "not-the-secret", algorithm="HS256")
    assert (await anon.get("/api/inventory", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    old = jwt.encode({"sub": "1", "st": 1, "exp": datetime.now(UTC) - timedelta(minutes=1)},
                     get_settings().auth_secret, algorithm="HS256")
    r = await anon.get("/api/inventory", headers={"Authorization": f"Bearer {old}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


async def test_token_for_a_store_you_are_not_in(anon):
    # A validly signed token naming a store the person isn't part of gets nothing.
    token = make_token(RAMESH, 2)
    assert (await anon.get("/api/inventory", headers={"Authorization": f"Bearer {token}"})).status_code == 403


async def test_pin_token_cannot_switch_store(anon):
    token = make_token(RAMESH, 1)
    r = await anon.get("/api/inventory", headers={"Authorization": f"Bearer {token}", "X-Store": "2"})
    assert r.status_code == 403


async def test_floor_worker_has_no_desk(api, mgr_api):
    assert (await api.get("/api/approvals")).status_code == 403
    assert (await api.get("/api/events")).status_code == 403
    assert (await api.get("/api/balances")).status_code == 403
    assert (await api.get("/api/team")).status_code == 403
    assert (await mgr_api.get("/api/approvals")).status_code == 200


async def test_approver_is_the_signed_in_manager(api, mgr_api):
    r = await mgr_api.post("/api/approvals/999/decision", json={"approve": True, "approver_id": 1})
    assert r.status_code == 409  # reached the decision logic as the manager (no such request)
    assert (await api.post("/api/approvals/999/decision", json={"approve": True})).status_code == 403


async def test_query_token_for_feeds_and_images(anon):
    assert (await anon.get("/api/inventory", params={"token": make_token(RAMESH, 1)})).status_code == 200


async def test_revoked_member_is_cut_off_at_once(mgr_api):
    async with as_user(RAMESH) as ramesh:
        assert (await ramesh.get("/api/inventory")).status_code == 200
        team = (await mgr_api.get("/api/team")).json()
        mid = next(p["membership_id"] for p in team if p["employee_id"] == RAMESH)
        assert (await mgr_api.post(f"/api/team/{mid}", json={"action": "revoke"})).json()["status"] == "revoked"
        r = await ramesh.get("/api/inventory")  # same token, next request
        assert r.status_code == 403 and "no longer have access" in r.json()["detail"]
        await mgr_api.post(f"/api/team/{mid}", json={"action": "restore"})
        assert (await ramesh.get("/api/inventory")).status_code == 200


def test_voice_socket_refuses_anonymous():
    with TestClient(app) as client, pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/voice?employee_id=3") as ws:
            ws.receive_text()
    assert e.value.code == 4401


async def test_voice_socket_refuses_another_store():
    from app.auth import websocket_user

    class FakeSocket:
        def __init__(self, **params):
            self.query_params = params

    assert (await websocket_user(FakeSocket(token=make_token(RAMESH, 1), store="1"))).store_id == 1
    assert await websocket_user(FakeSocket(token=make_token(RAMESH, 1), store="2")) is None
    assert await websocket_user(FakeSocket(token=make_token(RAMESH, 2))) is None
