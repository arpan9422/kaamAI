"""Smart reorder: base numbers from our records, Gemini's change kept in bounds, orders approved by a person."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import reorder
from app.db import SessionLocal
from app.models import Inventory, Product, Shipment, ShipmentItem
from app.tools import execute
from tests.conftest import as_user


async def sell(sku: str, qty: int, days_ago: int = 3) -> None:
    async with SessionLocal() as db, db.begin():
        p = await db.scalar(select(Product).where(Product.sku == sku))
        at = datetime.now(UTC) - timedelta(days=days_ago)
        s = Shipment(order_ref=None, destination="Pune", status="delivered", created_at=at, dispatched_at=at)
        db.add(s)
        await db.flush()
        db.add(ShipmentItem(shipment_id=s.id, product_id=p.id, quantity=qty))


async def set_stock(sku: str, on_hand: int) -> None:
    async with SessionLocal() as db, db.begin():
        p = await db.scalar(select(Product).where(Product.sku == sku))
        for inv in (await db.scalars(select(Inventory).where(Inventory.product_id == p.id))).all():
            inv.on_hand, inv.reserved = 0, 0
        inv = await db.scalar(select(Inventory).where(Inventory.product_id == p.id))
        inv.on_hand = on_hand


@pytest.fixture
def gemini(monkeypatch):
    said = {"adjustments": [], "sources": []}
    asked: list[list[dict]] = []

    async def fake(table, city, today, lead):
        asked.append(table)
        return said["adjustments"], said["sources"]

    monkeypatch.setattr(reorder, "ask_gemini", fake)
    reorder._ai_cache.clear()
    return said, asked


async def test_base_quantity_covers_lead_time_plus_two_weeks(gemini):
    await sell("BISC-GLU", 280)  # 10 a day over 28 days
    await set_stock("BISC-GLU", 50)
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=False)
    row = next(r for r in s["rows"] if r["sku"] == "BISC-GLU")
    # (3 days lead + 14) x 10 a day = 170, minus 50 in stock.
    assert row["per_day"] == 10 and row["days_left"] == 5 and row["base"] == 120 and row["quantity"] == 120
    assert "10.0 a day" in row["reason"] or "10 a day" in row["reason"]
    assert any(g["lines"][0]["sku"] == "BISC-GLU" for g in s["groups"])


async def test_gemini_change_is_clamped(gemini):
    await sell("BISC-GLU", 280)
    await set_stock("BISC-GLU", 50)
    gemini[0]["adjustments"] = [{"sku": "BISC-GLU", "quantity": 9999, "reason": "Diwali in 10 days"},
                                {"sku": "NOPE", "quantity": 5}]
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=True)
    row = next(r for r in s["rows"] if r["sku"] == "BISC-GLU")
    assert row["quantity"] == 240 and row["reason"] == "Diwali in 10 days" and s["ai"]
    gemini[0]["adjustments"] = [{"sku": "BISC-GLU", "quantity": -40}]
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=True, refresh=True)
    assert next(r for r in s["rows"] if r["sku"] == "BISC-GLU")["quantity"] == 0


async def test_open_purchase_orders_count_as_coming(gemini):
    await sell("BISC-GLU", 280)
    await set_stock("BISC-GLU", 50)
    async with as_user(3) as owner:
        po = (await owner.post("/api/purchase-orders", json={
            "supplier": "Shree Traders", "lines": [{"sku": "BISC-GLU", "quantity": 100, "rate": 400}]})).json()
        assert po["status"] == "draft" and "Glucose Biscuits" in po["text"] and "100 carton" in po["text"]
        r = (await owner.get("/api/reorder?ai=false")).json()
        assert next(x for x in r["rows"] if x["sku"] == "BISC-GLU")["base"] == 20
        assert (await owner.post(f"/api/purchase-orders/{po['id']}", json={"status": "received"})).json()["status"] == "received"
        again = await owner.post(f"/api/purchase-orders/{po['id']}", json={"status": "sent"})
        assert again.status_code == 409


async def test_floor_workers_see_no_reorder(api, ctx):
    assert (await api.get("/api/reorder")).status_code == 403
    assert (await execute(ctx, "get_reorder_suggestions", {}))["reason"] == "not_permitted"


async def test_voice_tool_gives_top_items(gemini):
    from tests.test_purchases import manager_ctx

    await sell("BISC-GLU", 280)
    await set_stock("BISC-GLU", 50)
    r = await execute(await manager_ctx(), "get_reorder_suggestions", {})
    assert r["ok"] and r["top"][0]["name"].startswith("Glucose Biscuits") and r["top"][0]["order"] == 120
    assert not gemini[1]  # voice never waits for Gemini


async def test_purchase_orders_stay_in_their_store(gemini):
    async with as_user(3) as owner:
        po = (await owner.post("/api/purchase-orders", json={
            "supplier": "Shree Traders", "lines": [{"sku": "BISC-GLU", "quantity": 5}]})).json()
    async with as_user(5, 2) as meera:
        assert all(p["id"] != po["id"] for p in (await meera.get("/api/purchase-orders")).json())
        assert (await meera.post(f"/api/purchase-orders/{po['id']}", json={"status": "cancelled"})).status_code == 404


async def test_busy_gemini_is_said_plainly(monkeypatch):
    async def busy(*a):
        raise reorder.GeminiUnavailable("429")

    monkeypatch.setattr(reorder, "ask_gemini", busy)
    reorder._ai_cache.clear()
    await sell("BISC-GLU", 280)
    async with SessionLocal() as db:
        s = await reorder.suggestions(db, 1, ai=True)
    assert s["ai"] is False and "busy" in s["ai_problem"]
    assert next(r for r in s["rows"] if r["sku"] == "BISC-GLU")["quantity"] > 0
