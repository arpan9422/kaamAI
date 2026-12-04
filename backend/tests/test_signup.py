"""Firebase sign-up: a new worker waits until a manager approves; PINs keep working alongside."""

import base64
import json

import httpx
import pytest

from app import auth
from app.auth import User, make_token
from app.config import get_settings
from app.main import app


def fake_firebase_token(uid: str) -> str:
    """Shaped like a Firebase ID token (RS256 header); FakeFirebase below 'verifies' it."""
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{b64({'alg': 'RS256', 'kid': 'test'})}.{b64({'uid': uid})}.sig"


ACCOUNTS = {
    "priya": {"uid": "fb-priya", "email": "priya@example.com", "name": "Priya S"},
    "anil": {"uid": "fb-anil", "email": "anil@example.com"},
}


class FakeFirebase:
    @staticmethod
    def verify_id_token(token):
        uid = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["uid"]
        for a in ACCOUNTS.values():
            if a["uid"] == uid:
                return a
        raise ValueError("unknown")


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_mode", "both")
    monkeypatch.setattr(auth, "_firebase", lambda: FakeFirebase)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


def bearer(who: str) -> dict:
    return {"Authorization": f"Bearer {fake_firebase_token(ACCOUNTS[who]['uid'])}"}


async def test_signup_waits_for_manager_then_works(client):
    priya = bearer("priya")
    assert (await client.get("/api/auth/account", headers=priya)).json()["state"] == "none"

    r = await client.post("/api/auth/signup", headers=priya, json={"name": "Priya Shinde", "language": "marathi"})
    assert r.json() == {"state": "pending"}
    assert (await client.get("/api/auth/account", headers=priya)).json()["state"] == "pending"
    # Waiting: no access to anything yet.
    assert (await client.get("/api/auth/me", headers=priya)).status_code == 403
    assert (await client.get("/api/inventory", headers=priya)).status_code == 403

    # The manager (signed in with Firebase, linked by email to the seeded Anil) sees and approves it.
    anil = bearer("anil")
    waiting = (await client.get("/api/signups", headers=anil)).json()
    assert [w["name"] for w in waiting] == ["Priya Shinde"] and waiting[0]["language"] == "marathi"
    r = await client.post(f"/api/signups/{waiting[0]['id']}", headers=anil, json={"approve": True})
    assert r.json()["approved"] is True

    me = (await client.get("/api/auth/me", headers=priya)).json()
    assert me["name"] == "Priya Shinde" and me["role"] == "employee"
    assert (await client.get("/api/signups", headers=anil)).json() == []


async def test_rejected_signup_stays_out(client):
    priya = bearer("priya")
    await client.post("/api/auth/signup", headers=priya, json={"name": "Priya Shinde"})
    anil = bearer("anil")
    sid = (await client.get("/api/signups", headers=anil)).json()[0]["id"]
    await client.post(f"/api/signups/{sid}", headers=anil, json={"approve": False})
    assert (await client.get("/api/auth/account", headers=priya)).json()["state"] == "rejected"
    assert (await client.get("/api/auth/me", headers=priya)).status_code == 403
    r = await client.post("/api/auth/signup", headers=priya, json={"name": "Priya again"})
    assert r.status_code == 403


async def test_only_managers_decide(client):
    priya = bearer("priya")
    await client.post("/api/auth/signup", headers=priya, json={"name": "Priya Shinde"})
    ramesh = {"Authorization": f"Bearer {make_token(User(id=1, name='Ramesh Yadav', role='employee'))}"}
    assert (await client.get("/api/signups", headers=ramesh)).status_code == 403
    assert (await client.post("/api/signups/4", headers=ramesh, json={"approve": True})).status_code == 403


async def test_pin_tokens_still_work_in_both_mode(client):
    r = await client.post("/api/auth/login", json={"login_id": "anil", "pin": "9999"})
    token = r.json()["token"]
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})).json()["role"] == "manager"
    cfg = (await client.get("/api/auth/config")).json()
    assert cfg["mode"] == "both" and "firebase" in cfg
