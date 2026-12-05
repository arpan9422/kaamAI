"""AI credits: a free trial, a price per AI action, a small grace, then AI pauses."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app import credits, importer, reorder
from app.db import SessionLocal
from app.models import CreditAccount, CreditEntry, Store
from app.tools import execute, vision
from seed.seed import DEMO_CREDITS
from tests.conftest import as_user

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


async def set_account(store_id: int, trial: int, paid: int, expires: datetime | None = None) -> None:
    await credits.balance(store_id)  # make sure the account exists
    async with SessionLocal() as db, db.begin():
        await db.execute(update(CreditAccount).where(CreditAccount.store_id == store_id).values(
            trial_credits=trial, paid_credits=paid,
            trial_expires_at=expires or datetime.now(UTC) + timedelta(days=5)))


async def entries(store_id: int, kind: str | None = None) -> list[CreditEntry]:
    async with SessionLocal() as db:
        q = select(CreditEntry).where(CreditEntry.store_id == store_id).order_by(CreditEntry.id)
        if kind:
            q = q.where(CreditEntry.kind == kind)
        return list((await db.scalars(q)).all())


async def new_store() -> int:
    async with SessionLocal() as db, db.begin():
        s = Store(code="TEST99", name="Test Store", city="Pune", settings={})
        db.add(s)
        await db.flush()
        return s.id


async def test_new_store_gets_a_14_day_trial_once():
    sid = await new_store()
    b = await credits.start_trial(sid)
    assert (b.trial, b.paid, b.total, b.trial_days_left) == (500, 0, 500, 14) and not b.paused
    await credits.start_trial(sid)
    assert [e.delta for e in await entries(sid, "trial")] == [500]


async def test_seeded_demo_store_has_trial_and_demo_credits():
    b = await credits.balance(1)
    assert b.trial == 500 and b.paid == DEMO_CREDITS


async def test_trial_is_spent_first_then_top_ups():
    await set_account(1, trial=3, paid=10)
    b = await credits.spend(1, "bill_scan", employee_id=3)  # 2 credits
    assert (b.trial, b.paid) == (1, 10)
    b = await credits.spend(1, "reorder_plan")  # 5: 1 from the trial, 4 from top-ups
    assert (b.trial, b.paid, b.total) == (0, 6, 6)
    usage = await entries(1, "usage")
    assert [(e.action, e.delta, e.balance_after) for e in usage] == [("bill_scan", -2, 11), ("reorder_plan", -5, 6)]
    assert usage[0].employee_id == 3


async def test_expired_trial_is_cleared_once():
    await set_account(1, trial=200, paid=7, expires=datetime.now(UTC) - timedelta(minutes=1))
    b = await credits.balance(1)
    assert (b.trial, b.total, b.trial_days_left) == (0, 7, 0)
    await credits.balance(1)
    assert [e.delta for e in await entries(1, "expire")] == [-200]


async def test_grace_then_pause():
    await set_account(1, trial=0, paid=-49)
    assert (await credits.ensure(1)).total == -49  # still allowed: inside the grace
    b = await credits.spend(1, "voice_turn")
    assert b.total == -50 and b.paused
    with pytest.raises(credits.CreditsPaused):
        await credits.ensure(1)


async def test_spends_at_the_same_time_are_all_counted():
    await set_account(1, trial=0, paid=100)
    await asyncio.gather(*(credits.spend(1, "voice_turn") for _ in range(10)))
    assert (await credits.balance(1)).total == 90


async def test_grant_is_idempotent_per_ref():
    before = (await credits.balance(2)).total
    assert await credits.grant(2, "topup", 300, ref="pay_123")
    assert not await credits.grant(2, "topup", 300, ref="pay_123")
    assert (await credits.balance(2)).total == before + 300


async def test_admin_command_tops_up_by_store_code(capsys):
    before = (await credits.balance(2)).total
    await credits._main(["grant", "nashk2", "250", "--note", "Paid by UPI"])
    assert (await credits.balance(2)).total == before + 250
    assert "NASHK2" in capsys.readouterr().out
    assert (await entries(2, "topup"))[-1].meta == {"note": "Paid by UPI"}


async def test_credits_page_for_managers_only():
    await credits.spend(1, "camera_count")
    async with as_user(3) as owner:
        r = (await owner.get("/api/credits")).json()
    assert r["balance"]["total"] == 500 + DEMO_CREDITS - 2 and r["prices"]["voice_turn"] == 1
    assert r["usage"][0]["action"] == "camera_count" and r["usage"][0]["credits"] == 2 and not r["can_buy"]
    async with as_user(1) as ramesh:
        assert (await ramesh.get("/api/credits")).status_code == 403
        assert (await ramesh.get("/api/credits/balance")).json()["paused"] is False


# ---------------------------------------------------------------- where credits are charged

@pytest.fixture
def paused():
    async def go(store_id: int = 1):
        await set_account(store_id, trial=0, paid=-60)
    return go


async def test_camera_count_costs_two_and_stops_when_paused(ctx, monkeypatch, paused):
    async def fake(data, prompt, schema):
        return [{"count": 40, "model": "a"}, {"count": 40, "model": "b"}]

    monkeypatch.setattr(vision, "count_frame", fake)
    vision.set_frame(ctx, JPEG)
    before = (await credits.balance(1)).total
    assert (await execute(ctx, "look_and_count", {"what": "cartons"}))["count"] == 40
    assert (await credits.balance(1)).total == before - 2
    await paused()
    r = await execute(ctx, "look_and_count", {"what": "cartons"})
    assert r["ok"] is False and "credits" in r["error"]


async def test_bill_scan_is_refused_when_paused(api, paused, tmp_path, monkeypatch):
    from app import bills

    monkeypatch.setattr(bills, "upload_dir", lambda: tmp_path)
    up = (await api.post("/api/uploads", files={"file": ("bill.jpg", b"\xff\xd8fake", "image/jpeg")})).json()
    await paused()
    r = await api.post("/api/bills/scan", json={"attachment_id": up["id"]})
    assert r.status_code == 402 and r.json()["credits_paused"]


async def test_register_pages_are_charged_only_when_read(monkeypatch):
    from app import bills

    async def fake(images, kind):
        (data, _), = images
        if data.endswith(b"2"):
            raise bills.BillError("blurry")
        return {"rows": [{"name": "Rice", "quantity": 1}]}

    monkeypatch.setattr(importer, "read_register", fake)
    files = [("files", (f"p{i}.jpg", b"\xff\xd8\xff\xe0p" + str(i).encode(), "image/jpeg")) for i in (1, 2, 3)]
    before = (await credits.balance(1)).total
    async with as_user(3) as owner:
        assert (await owner.post("/api/import/scan", data={"kind": "stock"}, files=files)).status_code == 200
    assert (await credits.balance(1)).total == before - 2  # pages 1 and 3


async def test_reorder_charges_only_a_new_gemini_look(monkeypatch, paused):
    from tests.test_reorder import sell, set_stock

    asked = []

    async def fake(table, city, today, lead):
        asked.append(1)
        return [{"sku": "BISC-GLU", "quantity": 150, "reason": "Diwali"}], []

    monkeypatch.setattr(reorder, "ask_gemini", fake)
    reorder._ai_cache.clear()
    await sell("BISC-GLU", 280)
    await set_stock("BISC-GLU", 50)
    before = (await credits.balance(1)).total
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=True)
        assert s["ai"] and len(asked) == 1
        again = await reorder.suggestions(db, 1, ai=True)  # reuses the last look: free
    assert again["ai"] and len(asked) == 1
    assert next(r for r in again["rows"] if r["sku"] == "BISC-GLU")["reason"] == "Diwali"
    assert (await credits.balance(1)).total == before - 5
    await paused()
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=True, refresh=True)
    assert not s["ai"] and "credits" in s["ai_problem"] and len(asked) == 1
