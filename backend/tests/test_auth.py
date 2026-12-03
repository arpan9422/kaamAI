"""Sign-in and access rules."""

from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import auth
from app.auth import User, hash_pin, make_token, verify_pin
from app.config import get_settings
from app.main import app


@pytest.fixture
async def anon():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


def test_pin_hashing():
    h = hash_pin("1111")
    assert h != "1111" and verify_pin("1111", h) and not verify_pin("1112", h) and not verify_pin("1111", None)


async def test_login_with_pin(anon):
    r = await anon.post("/api/auth/login", json={"login_id": "Anil", "pin": "9999"})
    assert r.status_code == 200 and r.json()["user"] == {"id": 3, "name": "Anil Mehta", "role": "manager"}
    me = await anon.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["role"] == "manager"


async def test_wrong_pin_and_unknown_user_look_the_same(anon):
    a = await anon.post("/api/auth/login", json={"login_id": "anil", "pin": "0000"})
    b = await anon.post("/api/auth/login", json={"login_id": "nobody", "pin": "9999"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


async def test_everything_needs_sign_in(anon):
    assert (await anon.get("/api/health")).status_code == 200
    for path in ["/api/inventory", "/api/shipments", "/api/approvals", "/api/pnl"]:
        assert (await anon.get(path)).status_code == 401, path
    assert (await anon.post("/api/ui/tool", json={"tool": "check_stock", "args": {}})).status_code == 401


async def test_bad_and_expired_tokens(anon):
    forged = jwt.encode({"sub": "3", "role": "manager"}, "not-the-secret", algorithm="HS256")
    assert (await anon.get("/api/inventory", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    old = jwt.encode({"sub": "1", "exp": datetime.now(UTC) - timedelta(minutes=1)}, get_settings().auth_secret,
                     algorithm="HS256")
    r = await anon.get("/api/inventory", headers={"Authorization": f"Bearer {old}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


async def test_role_from_the_database_not_the_token(anon):
    # A token claiming "manager" for an employee doesn't make them one.
    fake = make_token(User(id=1, name="Ramesh", role="manager"))
    assert (await anon.get("/api/approvals", headers={"Authorization": f"Bearer {fake}"})).status_code == 403


async def test_employees_see_only_their_own(api, mgr_api):
    assert (await api.get("/api/approvals")).status_code == 403
    assert (await api.get("/api/events")).status_code == 403
    assert (await mgr_api.get("/api/approvals")).status_code == 200


async def test_approver_is_the_signed_in_manager(api, mgr_api):
    r = await mgr_api.post("/api/approvals/999/decision", json={"approve": True, "approver_id": 1})
    assert r.status_code == 409  # reached the decision logic as the manager (no such request)
    assert (await api.post("/api/approvals/999/decision", json={"approve": True})).status_code == 403


async def test_query_token_for_feeds_and_images(anon):
    token = make_token(User(id=1, name="", role="employee"))
    assert (await anon.get("/api/inventory", params={"token": token})).status_code == 200


def test_voice_socket_refuses_anonymous():
    with TestClient(app) as client, pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/voice?employee_id=3") as ws:
            ws.receive_text()
    assert e.value.code == 4401


async def test_firebase_mode_maps_email_to_employee(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_mode", "firebase")

    class FakeFirebase:
        @staticmethod
        def verify_id_token(token):
            if token != "good":
                raise ValueError("bad token")
            return {"uid": "fb-uid-anil", "email": "ANIL@example.com"}

    monkeypatch.setattr(auth, "_firebase", lambda: FakeFirebase)
    user = await auth.user_from_token("good")
    assert user.id == 3 and user.is_manager
    with pytest.raises(Exception):
        await auth.user_from_token("bad")
