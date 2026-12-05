"""Stores and teams: start a store, join by code or invite, positions, limits, guardrails."""

import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update

from app import approvals, auth
from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Invite
from app.tools import execute
from tests.conftest import as_user, member, user_says

RAMESH, SUNITA, ANIL, KAVITA = 1, 2, 3, 4


def fake_firebase_token(uid: str) -> str:
    """Shaped like a Firebase ID token (RS256 header); FakeFirebase below 'verifies' it."""
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{b64({'alg': 'RS256', 'kid': 'test'})}.{b64({'uid': uid})}.sig"


ACCOUNTS = {
    "priya": {"uid": "fb-priya", "email": "priya@example.com", "name": "Priya S"},
    "vikram": {"uid": "fb-vikram", "email": "vikram@example.com", "name": "Vikram R"},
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


def bearer(who: str, store: int | None = None) -> dict:
    h = {"Authorization": f"Bearer {fake_firebase_token(ACCOUNTS[who]['uid'])}"}
    if store is not None:
        h["X-Store"] = str(store)
    return h


async def membership_of(mgr, employee_id: int) -> int:
    return next(p["membership_id"] for p in (await mgr.get("/api/team")).json() if p["employee_id"] == employee_id)


async def position_id(mgr, name: str) -> int:
    return next(p["id"] for p in (await mgr.get("/api/positions")).json()["positions"] if p["name"] == name)


# ---------------------------------------------------------------- starting a store

async def test_new_owner_starts_a_store_with_its_own_data(client):
    priya = bearer("priya")
    assert (await client.get("/api/auth/account", headers=priya)).json()["stores"] == []
    assert (await client.get("/api/inventory", headers=priya)).status_code == 403

    r = await client.post("/api/stores", headers=priya,
                          json={"store_name": "Shinde Traders", "city": "Satara", "your_name": "Priya Shinde"})
    sid, code = r.json()["store_id"], r.json()["code"]
    assert len(code) == 6 and code.isalnum() and not set(code) & set("0O1I")

    me = (await client.get("/api/auth/me", headers=bearer("priya", sid))).json()
    assert me["is_owner"] and me["store_name"] == "Shinde Traders" and me["name"] == "Priya Shinde"
    # A new store is empty: none of the demo store's stock, orders or money.
    assert (await client.get("/api/inventory", headers=bearer("priya", sid))).json() == []
    assert (await client.get("/api/balances", headers=bearer("priya", sid))).json() == []
    names = {p["name"] for p in (await client.get("/api/positions", headers=bearer("priya", sid))).json()["positions"]}
    assert names == {"Owner", "Manager", "Floor worker"}
    # A free trial of AI credits.
    c = (await client.get("/api/credits", headers=bearer("priya", sid))).json()["balance"]
    assert c["trial"] == 500 and c["trial_days_left"] == 14
    # Sample catalogue: products, no stock.
    assert (await client.post("/api/store/sample-catalogue", headers=bearer("priya", sid))).json()["ok"]
    inv = (await client.get("/api/inventory", headers=bearer("priya", sid))).json()
    assert inv and all(i["on_hand"] == 0 for i in inv)


async def test_person_in_two_stores_must_choose(client):
    r = await client.post("/api/stores", headers=bearer("anil"), json={"store_name": "Mehta Two", "city": "Pune"})
    second = r.json()["store_id"]
    assert (await client.get("/api/auth/me", headers=bearer("anil"))).status_code == 409
    assert (await client.get("/api/auth/me", headers=bearer("anil", 1))).json()["store_id"] == 1
    assert (await client.get("/api/auth/me", headers=bearer("anil", second))).json()["store_id"] == second
    stores = (await client.get("/api/auth/account", headers=bearer("anil"))).json()["stores"]
    assert {s["store_id"] for s in stores} == {1, second}


# ---------------------------------------------------------------- joining by code

async def test_join_by_code_waits_for_a_manager(client, mgr_api):
    assert (await client.get("/api/join/pune01")).json()["name"] == "KaamAI Demo Warehouse"
    assert (await client.get("/api/join/XXXXXX")).status_code == 404

    vikram = bearer("vikram")
    r = await client.post("/api/join/PUNE01", headers=vikram, json={"name": "Vikram Rao", "language": "hindi"})
    assert r.json() == {"store_id": 1, "status": "pending"}
    r = await client.get("/api/inventory", headers=vikram)
    assert r.status_code == 403 and "waiting" in r.json()["detail"]

    team = (await mgr_api.get("/api/team")).json()
    assert team[0]["name"] == "Vikram Rao" and team[0]["status"] == "pending"  # requests first
    sup = await position_id(mgr_api, "Supervisor")
    r = await mgr_api.post(f"/api/team/{team[0]['membership_id']}", json={"action": "approve", "position_id": sup})
    assert r.json()["status"] == "active"
    me = (await client.get("/api/auth/me", headers=vikram)).json()
    assert me["position"] == "Supervisor" and me["language"] == "hindi"


async def test_turned_down_person_cannot_ask_again(client, mgr_api):
    await client.post("/api/join/PUNE01", headers=bearer("vikram"), json={"name": "Vikram Rao"})
    mid = (await mgr_api.get("/api/team")).json()[0]["membership_id"]
    await mgr_api.post(f"/api/team/{mid}", json={"action": "reject"})
    r = await client.post("/api/join/PUNE01", headers=bearer("vikram"), json={"name": "Vikram Rao"})
    assert r.status_code == 403


# ---------------------------------------------------------------- invite links

async def test_invite_link_lets_them_straight_in_once(client, mgr_api):
    acct = await position_id(mgr_api, "Supervisor")
    inv = (await mgr_api.post("/api/invites", json={"name": "Priya", "contact": "+91 98xxxxxx", "position_id": acct})).json()
    token = inv["token"]
    assert (await client.get(f"/api/invites/open/{token}")).json()["position"] == "Supervisor"

    r = await client.post(f"/api/invites/open/{token}", headers=bearer("priya"), json={"language": "marathi"})
    assert r.json() == {"store_id": 1, "status": "active"}
    assert (await client.get("/api/auth/me", headers=bearer("priya"))).json()["position"] == "Supervisor"
    # Single use.
    assert (await client.post(f"/api/invites/open/{token}", headers=bearer("vikram"), json={})).status_code == 404


async def test_expired_invite_does_nothing(client, mgr_api):
    inv = (await mgr_api.post("/api/invites", json={"name": "Vikram", "position_id": await position_id(mgr_api, "Floor worker")})).json()
    async with SessionLocal() as db, db.begin():
        await db.execute(update(Invite).where(Invite.id == inv["id"]).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    assert (await client.post(f"/api/invites/open/{inv['token']}", headers=bearer("vikram"), json={})).status_code == 404


# ---------------------------------------------------------------- guardrails

async def test_only_the_team_managers_manage_the_team(api):
    assert (await api.get("/api/team")).status_code == 403
    assert (await api.post("/api/invites", json={"name": "Xavier", "position_id": 1})).status_code == 403


async def test_manager_cannot_make_owners_or_touch_owners():
    async with as_user(KAVITA) as kavita:  # Manager: manage_team, not an owner
        owner = await position_id(kavita, "Owner")
        sunita = await membership_of(kavita, SUNITA)
        anil = await membership_of(kavita, ANIL)
        r = await kavita.post(f"/api/team/{sunita}", json={"action": "set_position", "position_id": owner})
        assert r.status_code == 403
        assert (await kavita.post(f"/api/team/{anil}", json={"action": "revoke"})).status_code == 403
        assert (await kavita.post("/api/invites", json={"name": "Xavier", "position_id": owner})).status_code == 403
        me = await membership_of(kavita, KAVITA)
        assert (await kavita.post(f"/api/team/{me}", json={"action": "set_position",
                                                           "position_id": owner})).status_code == 403
        # Positions and store settings are the owner's.
        assert (await kavita.post("/api/positions", json={"name": "Boss", "permissions": []})).status_code == 403
        assert (await kavita.patch("/api/store", json={"name": "Mine now"})).status_code == 403
        # But Kavita runs the floor team.
        assert (await kavita.post(f"/api/team/{sunita}", json={"action": "revoke"})).json()["status"] == "revoked"


async def test_store_always_keeps_an_owner(mgr_api):
    anil = await membership_of(mgr_api, ANIL)
    r = await mgr_api.post(f"/api/team/{anil}", json={"action": "revoke"})
    assert r.status_code == 403  # can't change your own access
    # Make Kavita a second owner; then she may step Anil down, but not herself as the last one.
    kavita = await membership_of(mgr_api, KAVITA)
    owner = await position_id(mgr_api, "Owner")
    await mgr_api.post(f"/api/team/{kavita}", json={"action": "set_position", "position_id": owner})
    async with as_user(KAVITA) as k:
        assert (await k.post(f"/api/team/{anil}", json={"action": "revoke"})).json()["status"] == "revoked"
    async with as_user(KAVITA) as k:
        r = await k.post(f"/api/team/{kavita}", json={"action": "revoke"})
        assert r.status_code == 403


async def test_join_code_is_only_shown_to_team_managers(api, mgr_api):
    assert "code" not in (await api.get("/api/store")).json()
    assert (await mgr_api.get("/api/store")).json()["code"] == "PUNE01"
    new = (await mgr_api.post("/api/store/code")).json()["code"]
    assert new != "PUNE01" and (await mgr_api.get(f"/api/join/{new}")).status_code == 200
    assert (await mgr_api.get("/api/join/PUNE01")).status_code == 404


# ---------------------------------------------------------------- positions and limits

async def test_position_editor_validates(mgr_api):
    bad = await mgr_api.post("/api/positions", json={"name": "X", "permissions": ["fly"]})
    assert bad.status_code in (400, 422)
    r = await mgr_api.post("/api/positions", json={"name": "Cashier", "permissions": ["record_payment", "see_money"],
                                                   "limits": {"payment_amount": "15000"}})
    pid = r.json()["id"]
    pos = next(p for p in (await mgr_api.get("/api/positions")).json()["positions"] if p["id"] == pid)
    assert pos["limits"] == {"payment_amount": 15000} and pos["summary"] == ["Record payments received", "See balances"]
    assert (await mgr_api.post("/api/positions", json={"name": "cashier"})).status_code == 409
    owner = await position_id(mgr_api, "Owner")
    assert (await mgr_api.patch(f"/api/positions/{owner}", json={"name": "Owner", "permissions": []})).status_code == 403
    assert (await mgr_api.delete(f"/api/positions/{await position_id(mgr_api, 'Floor worker')}")).status_code == 409
    assert (await mgr_api.delete(f"/api/positions/{pid}")).json()["ok"]


async def test_position_without_a_permission_is_blocked_by_voice(ctx, mgr_api):
    driver = (await mgr_api.post("/api/positions", json={"name": "Driver", "permissions": ["deliver"]})).json()["id"]
    await mgr_api.post(f"/api/team/{await membership_of(mgr_api, RAMESH)}",
                       json={"action": "set_position", "position_id": driver})
    ctx.member = await member(RAMESH)
    await user_says(ctx, "4521 ke 10 carton bhejo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 10}]})
    assert r["reason"] == "not_permitted" and "Driver" in r["error"]
    r = await execute(ctx, "get_balance", {"party": "Gupta Wholesale"})
    assert r["reason"] == "not_permitted"


async def test_position_limit_overrides_the_store_default(ctx, mgr_api):
    # A Floor worker with a Rs 5,000 dispatch limit needs approval for a Rs 9,600 shipment.
    floor = await position_id(mgr_api, "Floor worker")
    perms = next(p for p in (await mgr_api.get("/api/positions")).json()["positions"] if p["id"] == floor)["permissions"]
    await mgr_api.patch(f"/api/positions/{floor}", json={"name": "Floor worker", "permissions": perms,
                                                         "limits": {"dispatch_value": 5000}})
    ctx.member = await member(RAMESH)
    await user_says(ctx, "4521 ke 20 carton bhejo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 20}]})
    assert "Rs 5,000" in r["needs_manager_approval"]


async def test_supervisor_approves_only_up_to_their_limit(ctx, mgr_api):
    # 4522: about Rs 64,000 of rice and oil, over the Rs 50,000 limit.
    await user_says(ctx, "4522 poora dispatch karo")
    await execute(ctx, "create_shipment", {"order_ref": "4522", "items": [
        {"product": "basmati", "quantity": 20}, {"product": "sunflower oil", "quantity": 10}]})
    await user_says(ctx, "haan")
    assert (await execute(ctx, "confirm_action", {}))["status"] == "sent_for_approval"
    [task] = await approvals.list_approvals()

    sup = await position_id(mgr_api, "Supervisor")
    await mgr_api.post(f"/api/team/{await membership_of(mgr_api, SUNITA)}",
                       json={"action": "set_position", "position_id": sup})
    await mgr_api.patch(f"/api/positions/{sup}", json={"name": "Supervisor", "permissions": ["approve", "dispatch"],
                                                       "limits": {"approve_up_to": 10000}})
    sunita = await member(SUNITA)
    assert not (await approvals.list_approvals(viewer=sunita))[0]["can_decide"]
    with pytest.raises(approvals.ApprovalError):
        await approvals.decide(task["id"], sunita, approve=True)

    await mgr_api.patch(f"/api/positions/{sup}", json={"name": "Supervisor", "permissions": ["approve", "dispatch"],
                                                       "limits": {"approve_up_to": 100000}})
    sunita = await member(SUNITA)
    assert (await approvals.decide(task["id"], sunita, approve=True))["status"] == "approved"
