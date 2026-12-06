"""The platform admin page: only the admin key opens it, and store sign-ins never do."""

import uuid

import httpx
import pytest

from app import credits
from app.api import admin
from app.config import get_settings
from app.main import app
from tests.conftest import as_user

KEY = "test-admin-key-" + "x" * 32


@pytest.fixture
async def anon(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_key", KEY)
    admin._FAILS.clear()
    admin._ALL_FAILS.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def adm(anon):
    r = await anon.post("/api/admin/login", json={"key": KEY})
    assert r.status_code == 200
    anon.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return anon


async def test_off_without_a_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_key", "")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.post("/api/admin/login", json={"key": "anything"})).status_code == 404
        assert (await c.get("/api/admin/overview")).status_code == 404


async def test_wrong_key_is_refused_then_slowed(anon):
    for _ in range(admin.PER_CLIENT):
        assert (await anon.post("/api/admin/login", json={"key": "wrong"})).status_code == 401
    # Even the right key waits once there were too many wrong tries.
    assert (await anon.post("/api/admin/login", json={"key": KEY})).status_code == 429


async def test_store_sign_ins_never_open_admin(anon):
    assert (await anon.get("/api/admin/overview")).status_code == 401
    async with as_user(3) as owner:  # the demo store's owner
        assert (await owner.get("/api/admin/overview")).status_code == 401
        assert (await owner.get("/api/admin/stores")).status_code == 401


async def test_admin_token_never_opens_a_store(adm):
    assert (await adm.get("/api/credits")).status_code == 401


async def test_changing_the_key_signs_admins_out(adm, monkeypatch):
    assert (await adm.get("/api/admin/overview")).status_code == 200
    monkeypatch.setattr(get_settings(), "admin_key", KEY + "-new")
    assert (await adm.get("/api/admin/overview")).status_code == 401


async def test_overview_and_stores(adm):
    o = (await adm.get("/api/admin/overview")).json()
    assert o["stores"] >= 2 and o["people"] >= 4
    assert set(o["active"]) == {"day", "week", "month"}
    stores = (await adm.get("/api/admin/stores")).json()
    pune = next(s for s in stores if s["id"] == 1)
    assert pune["owner"] and pune["people"] >= 4
    assert pune["credits"]["total"] > 0


async def test_store_people_show_who_is_above_whom(adm):
    d = (await adm.get("/api/admin/stores/1")).json()
    tiers = [p["tier"] for p in d["people"]]
    assert tiers[0] == "owner" and tiers == sorted(tiers, key=["owner", "manager", "floor"].index)
    assert {"owner", "manager", "floor"} <= set(tiers)
    assert d["credits"]["balance"]["total"] > 0
    assert (await adm.get("/api/admin/stores/999999")).status_code == 404


async def test_credits_used_are_counted_per_person(adm):
    await credits.spend(1, "camera_count", employee_id=1)
    d = (await adm.get("/api/admin/stores/1")).json()
    ramesh = next(p for p in d["people"] if p["employee_id"] == 1)
    assert ramesh["credits_30d"] >= credits.price("camera_count")


async def test_give_and_take_credits_once_per_click(adm):
    before = (await credits.balance(1)).total
    rid = uuid.uuid4().hex
    r = await adm.post("/api/admin/stores/1/credits", json={"credits": 250, "note": "Pilot", "request_id": rid})
    assert r.json()["done"] and r.json()["balance"]["total"] == before + 250
    again = await adm.post("/api/admin/stores/1/credits", json={"credits": 250, "request_id": rid})
    assert not again.json()["done"] and (await credits.balance(1)).total == before + 250
    r = await adm.post("/api/admin/stores/1/credits", json={"credits": -50, "request_id": uuid.uuid4().hex})
    assert r.json()["balance"]["total"] == before + 200
    bad = await adm.post("/api/admin/stores/1/credits", json={"credits": 0, "request_id": uuid.uuid4().hex})
    assert bad.status_code == 422


async def test_extend_the_free_trial(adm):
    b = await credits.balance(2)
    r = await adm.post("/api/admin/stores/2/trial", json={"days": 7, "request_id": uuid.uuid4().hex})
    assert r.status_code == 200
    after = r.json()["balance"]
    if b.trial > 0:
        assert after["trial_days_left"] >= b.trial_days_left + 6


# ---------------------------------------------------------------- website visits

PHONE_UA = {"user-agent": "Mozilla/5.0 (Linux; Android 14) Mobile Safari/537.36"}


def test_pages_are_grouped_and_private_links_hidden():
    from app.api.visits import group_path
    assert group_path("/") == "/"
    assert group_path("/manager/money?x=1") == "/manager/money"
    assert group_path("/invite/secret-token-123") == "/invite/:token"
    assert group_path("/join/PUNE01") == "/join/:code"
    assert group_path("/wp-admin/x") == "/other"
    assert group_path("/admin/store/3") is None  # the admin page doesn't count itself


async def test_visits_are_counted_for_the_admin(adm):
    from app.api import visits
    visits._SEEN.clear()
    before = (await adm.get("/api/admin/visits")).json()["totals"]["day"]
    r = await adm.post("/api/visit", json={"path": "/", "referrer": "https://www.linkedin.com/feed/"}, headers=PHONE_UA)
    assert r.status_code == 204
    await adm.post("/api/visit", json={"path": "/login"}, headers=PHONE_UA)
    # Not counted: bots and the admin page.
    await adm.post("/api/visit", json={"path": "/"}, headers={"user-agent": "Googlebot/2.1"})
    await adm.post("/api/visit", json={"path": "/admin"}, headers=PHONE_UA)
    v = (await adm.get("/api/admin/visits")).json()
    assert v["totals"]["day"]["views"] == before["views"] + 2
    assert any(p["name"] == "/login" for p in v["pages"])
    assert any(r["name"] == "www.linkedin.com" for r in v["referrers"])
    assert v["devices"]["phone"] >= 2


async def test_visits_need_the_admin_to_read(anon):
    assert (await anon.get("/api/admin/visits")).status_code == 401


# ---------------------------------------------------------------- who is signed in, and signing out

def _old_token(employee_id: int, store_id: int = 1) -> dict:
    """A sign-in made a minute ago (before any sign-out the test does now)."""
    import jwt
    from datetime import UTC, datetime, timedelta
    s = get_settings()
    t = datetime.now(UTC) - timedelta(minutes=1)
    tok = jwt.encode({"sub": str(employee_id), "st": store_id, "iat": t, "exp": t + timedelta(hours=1)},
                     s.auth_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {tok}"}


async def _clear_sign_outs():
    from sqlalchemy import update
    from app.db import SessionLocal
    from app.models import Employee
    async with SessionLocal() as db, db.begin():
        await db.execute(update(Employee).values(signed_out_at=None))


async def test_signed_in_list_and_signing_one_person_out(adm):
    await _clear_sign_outs()
    try:
        old = _old_token(2)
        assert (await adm.get("/api/auth/me", headers=old)).status_code == 200  # Sunita is in
        rows = (await adm.get("/api/admin/signed-in")).json()
        sunita = next(p for p in rows if p["employee_id"] == 2)
        assert sunita["stores"][0]["code"] and sunita["last_seen_at"]

        r = await adm.post("/api/admin/people/2/sign-out")
        assert r.json()["done"]
        assert (await adm.get("/api/auth/me", headers=old)).status_code == 401  # that sign-in stopped working
        assert all(p["employee_id"] != 2 for p in (await adm.get("/api/admin/signed-in")).json())
        async with as_user(2) as again:  # signing in again works
            assert (await again.get("/api/auth/me")).status_code == 200
        async with as_user(1) as other:  # nobody else was touched
            assert (await other.get("/api/auth/me")).status_code == 200
        assert (await adm.post("/api/admin/people/999999/sign-out")).status_code == 404
    finally:
        await _clear_sign_outs()


async def test_sign_out_everyone_needs_the_confirm_word(adm):
    await _clear_sign_outs()
    try:
        assert (await adm.post("/api/admin/sign-out-everyone", json={})).status_code == 422
        old1, old3 = _old_token(1), _old_token(3)
        r = await adm.post("/api/admin/sign-out-everyone", json={"confirm": "everyone"})
        assert r.json()["people"] >= 4
        assert (await adm.get("/api/auth/me", headers=old1)).status_code == 401
        assert (await adm.get("/api/auth/me", headers=old3)).status_code == 401
        assert (await adm.get("/api/admin/overview")).status_code == 200  # the admin stays in
    finally:
        await _clear_sign_outs()


async def test_sign_out_needs_the_admin(anon):
    assert (await anon.post("/api/admin/people/2/sign-out")).status_code == 401
    assert (await anon.post("/api/admin/sign-out-everyone", json={"confirm": "everyone"})).status_code == 401
    async with as_user(3) as owner:
        assert (await owner.post("/api/admin/sign-out-everyone", json={"confirm": "everyone"})).status_code == 401


# ---------------------------------------------------------------- when and where people signed in

ANDROID_CHROME = ("Mozilla/5.0 (Linux; Android 14; SM-A146B) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Mobile Safari/537.36")


def test_device_names():
    from app.signins import device_of
    assert device_of(ANDROID_CHROME) == "Android phone · Chrome"
    assert device_of("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
                     "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1") == "iPhone · Safari"
    assert device_of("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0") == "Windows computer · Edge"
    assert device_of("Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:132.0) Gecko/20100101 Firefox/132.0") == "Mac · Firefox"
    assert device_of(None) == device_of("something odd") == "Unknown device"


async def test_pin_sign_in_is_recorded_with_time_and_device(adm):
    from datetime import UTC, datetime
    await _clear_sign_outs()
    before = datetime.now(UTC).replace(microsecond=0)
    r = await adm.post("/api/auth/login", json={"store_code": "pune01", "login_id": "Anil", "pin": "9999"},
                       headers={"user-agent": ANDROID_CHROME, "Authorization": ""})
    assert r.status_code == 200
    me = {"Authorization": f"Bearer {r.json()['token']}"}
    assert (await adm.get("/api/auth/me", headers=me)).status_code == 200  # shows up as signed in

    rows = (await adm.get("/api/admin/signed-in")).json()
    anil = next(p for p in rows if p["employee_id"] == 3)
    newest = anil["sign_ins"][0]
    assert newest["device"] == "Android phone · Chrome" and newest["how"] == "PIN"
    assert datetime.fromisoformat(newest["at"]) >= before
    store = (await adm.get("/api/admin/stores/1")).json()
    assert next(p for p in store["people"] if p["employee_id"] == 3)["last_sign_in"]["device"] == "Android phone · Chrome"

    # Signed out: that sign-in no longer listed.
    await adm.post("/api/admin/people/3/sign-out")
    assert all(p["employee_id"] != 3 for p in (await adm.get("/api/admin/signed-in")).json())
    await _clear_sign_outs()


async def test_a_sign_in_is_saved_once():
    from datetime import UTC, datetime
    from sqlalchemy import func, select
    from app import signins
    from app.db import SessionLocal
    from app.models import SignIn
    at = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    for _ in range(3):
        await signins.record(4, "firebase", at, ANDROID_CHROME)
    signins._saved.clear()
    await signins.record(4, "firebase", at, ANDROID_CHROME)  # another server instance
    async with SessionLocal() as db:
        n = await db.scalar(select(func.count()).select_from(SignIn).where(SignIn.employee_id == 4, SignIn.signed_in_at == at))
    assert n == 1
