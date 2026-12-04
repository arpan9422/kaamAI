import uuid
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app import bills
from app.db import SessionLocal
from app.main import app
from app.models import LedgerEntry, Product, Purchase
from app.money import inr
from app.pnl import profit_and_loss
from app.rules.engine import outstanding, payable
from app.session_state import SessionState
from app.tools import ToolContext, execute
from tests.conftest import user_says
from tests.test_flow import stock

MANAGER_ID = 3


async def product(sku: str) -> Product:
    async with SessionLocal() as db:
        return await db.scalar(select(Product).where(Product.sku == sku))


async def owed_to(supplier: str) -> Decimal:
    async with SessionLocal() as db:
        return await payable(db, supplier)


async def manager_ctx():
    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(MANAGER_ID)
    heard = {"text": ""}
    c = ToolContext(session_id=state.session_id, employee_id=MANAGER_ID, state=state, user_utterance=lambda: heard["text"])
    c.extra["heard"] = heard
    return c


def test_indian_rupee_format():
    assert inr(178000) == "Rs 1,78,000" and inr(61500) == "Rs 61,500" and inr(12345678) == "Rs 1,23,45,678"


# ------------------------------------------------------------ receiving at a rate

async def test_missing_rate_asks_and_offers_last_rate(ctx):
    r = await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50})
    assert r["status"] == "needs_clarification" and r["missing"] == "unit_cost"
    assert "Rs 1,722 per bag from Shree Traders" in r["question"]


async def test_rate_is_compared_with_last_purchase(ctx):
    r = await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50, "unit_cost": 1750,
                                             "supplier": "Shree Traders", "bill_ref": "ST-9001"})
    assert "2% costlier than last time (Rs 1,722 from Shree Traders" in r["read_back"]
    assert "Bill no. ST-9001" in r["read_back"] and r["price_check"]["change_pct"] == 1.6
    r = await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50, "unit_cost": 1650})
    assert "4% cheaper" in r["read_back"]


async def test_big_price_jump_needs_manager(ctx):
    r = await execute(ctx, "receive_stock", {"product": "atta", "quantity": 20, "unit_cost": 400})  # last 344
    assert "16% higher than the last purchase (Rs 344)" in r["needs_manager_approval"]


async def test_receipt_updates_stock_average_cost_and_supplier_account(ctx):
    before = await owed_to("Shree Traders")
    await user_says(ctx, "50 bag chawal aaya 1750 ke rate pe Shree Traders se")
    await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50, "unit_cost": 1750,
                                         "supplier": "Shree Traders"})
    await user_says(ctx, "haan")
    r = await execute(ctx, "confirm_action", {})
    assert r["status"] == "committed" and await stock("RICE-BAS-25") == (130, 0)
    # (80 x 1,701 + 50 x 1,750) / 130
    assert (await product("RICE-BAS-25")).avg_cost == Decimal("1719.85")
    assert await owed_to("Shree Traders") == before + 87500
    async with SessionLocal() as db:
        latest = await db.scalar(select(Purchase).order_by(Purchase.id.desc()).limit(1))
    assert latest.unit_cost == 1750 and latest.supplier == "Shree Traders"


async def test_last_price_lookup(ctx):
    r = await execute(ctx, "get_last_price", {"product": "basmati"})
    assert r["recent_purchases"][0]["unit_cost"] == "1722.00" and r["selling_price"] == "2100.00"
    assert r["margin_pct"] == 19.0


# ------------------------------------------------------------ supplier payments

async def test_only_managers_pay_suppliers(ctx):
    r = await execute(ctx, "pay_supplier", {"supplier": "Shree Traders", "amount": 10000})
    assert r["reason"] == "not_permitted"


async def test_manager_pays_supplier(ctx):
    mgr = await manager_ctx()
    r = await execute(mgr, "pay_supplier", {"supplier": "Amul", "amount": 50000})
    assert r["reason"] == "over_payment"  # we owe Amul Depot 31,000
    await execute(mgr, "pay_supplier", {"supplier": "Amul", "amount": 20000, "mode": "upi"})
    await mgr.state.next_turn()
    mgr.extra["heard"]["text"] = "yes"
    r = await execute(mgr, "confirm_action", {})
    assert r["status"] == "committed" and "still owe Rs 11,000" in r["message"]


# ------------------------------------------------------------ profit & loss

async def test_dispatch_feeds_profit_and_loss(ctx):
    await user_says(ctx, "4521 ke 40 bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    async with SessionLocal() as db:
        pnl = await profit_and_loss(db, "today")
    biscuits = await product("BISC-GLU")
    assert Decimal(pnl["sales"]) == 480 * 40
    assert Decimal(pnl["cost_of_goods"]) == biscuits.avg_cost * 40
    assert Decimal(pnl["gross_profit"]) == (480 - biscuits.avg_cost) * 40
    assert pnl["by_product"][0]["name"].startswith("Glucose")


async def test_customer_is_charged_at_dispatch_not_packing(ctx):
    async with SessionLocal() as db:
        before = await outstanding(db, "Gupta Wholesale")
    await user_says(ctx, "4523 ka atta pack karo")
    await execute(ctx, "create_shipment", {"order_ref": "4523", "dispatch_now": False,
                                           "items": [{"product": "atta", "quantity": 50}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    async with SessionLocal() as db:
        assert await outstanding(db, "Gupta Wholesale") == before
    await execute(ctx, "update_dispatch_status", {"status": "dispatched"})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    async with SessionLocal() as db:
        assert await outstanding(db, "Gupta Wholesale") == before + 420 * 50


async def test_profit_is_for_managers_only(ctx):
    assert (await execute(ctx, "get_profit", {"period": "month"}))["reason"] == "not_permitted"
    r = await execute(await manager_ctx(), "get_profit", {"period": "month"})
    assert r["ok"] and "net_profit" in r


# ------------------------------------------------------------ bill photos



async def test_upload_rejects_non_images(api):
    r = await api.post("/api/uploads", files={"file": ("bill.txt", b"hello", "text/plain")})
    assert r.status_code == 400


async def test_bill_scan_matches_products_and_supplier(api, tmp_path, monkeypatch):
    monkeypatch.setattr(bills, "upload_dir", lambda: tmp_path)
    up = (await api.post("/api/uploads", files={"file": ("bill.jpg", b"\xff\xd8fakejpeg", "image/jpeg")},
                         data={"employee_id": "1"})).json()
    assert up["url"] == f"/api/uploads/{up['id']}"
    assert (await api.get(up["url"])).content == b"\xff\xd8fakejpeg"

    async def fake_reader(data, mime):
        return {"supplier": "Shree Traders Pvt Ltd", "bill_no": "ST/2291", "total": 98500,
                "items": [{"name": "Basmati Rice 25kg", "quantity": 50, "unit": "bag", "amount": 87500},
                          {"name": "Tur Dal", "quantity": 4, "unit": "bag", "rate": 2750}]}

    r = await bills.scan_attachment(up["id"], reader=fake_reader)
    assert r["supplier"] == "Shree Traders" and r["supplier_known"] and r["bill_no"] == "ST/2291"
    rice, dal = r["items"]
    assert rice["match"]["sku"] == "RICE-BAS-25" and rice["rate"] == 1750  # rate worked out from the amount
    assert dal["match"]["sku"] == "DAL-TOOR-25" and dal["rate"] == 2750


async def test_receipt_with_bill_photo(api, mgr_api, tmp_path, monkeypatch):
    monkeypatch.setattr(bills, "upload_dir", lambda: tmp_path)
    up = (await api.post("/api/uploads", files={"file": ("bill.png", b"\x89PNGfake", "image/png")})).json()
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock", "new_request": True, "args": {
        "product": "RICE-BAS-25", "quantity": 10, "unit_cost": 1750, "supplier": "Shree Traders",
        "attachment_id": up["id"]}})).json()
    assert "Bill photo attached" in r["result"]["read_back"]
    await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": r["session_id"]})
    [latest] = (await mgr_api.get("/api/purchases", params={"limit": 1})).json()
    assert latest["bill_url"] == up["url"] and latest["change_pct"] == 1.6


async def test_new_form_replaces_an_abandoned_draft(api):
    first = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock", "new_request": True,
                                                  "args": {"product": "atta", "quantity": 5, "unit_cost": 345}})).json()
    sid = first["session_id"]
    second = (await api.post("/api/ui/tool", json={"employee_id": 1, "session_id": sid, "tool": "receive_stock",
                                                   "new_request": True,
                                                   "args": {"product": "besan", "quantity": 5, "unit_cost": 740}})).json()
    assert "batch" not in second["result"]
    c = (await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": sid})).json()
    assert "Besan" in c["result"]["message"] and await stock("ATTA-10") == (150, 0)


async def test_ledger_has_purchase_entries(ctx):
    async with SessionLocal() as db:
        n = len((await db.scalars(select(LedgerEntry).where(LedgerEntry.type == "purchase"))).all())
    assert n == 5  # one per supplier in the seed


async def test_multi_item_bill_is_one_batch(api):
    """The purchase form sends one receive_stock per bill line; one Confirm saves them all."""
    first = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock", "new_request": True,
             "args": {"product": "RICE-BAS-25", "quantity": 50, "unit_cost": 1750, "supplier": "Shree Traders",
                      "bill_ref": "ST/2291"}})).json()
    sid = first["session_id"]
    second = (await api.post("/api/ui/tool", json={"employee_id": 1, "session_id": sid, "tool": "receive_stock",
              "new_request": False, "args": {"product": "DAL-TOOR-25", "quantity": 4, "unit_cost": 2750,
                                              "supplier": "Shree Traders", "bill_ref": "ST/2291"}})).json()
    assert len(second["result"]["batch"]) == 2
    c = (await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": sid})).json()
    assert c["result"]["status"] == "committed" and len(c["result"]["results"]) == 2
    assert await stock("RICE-BAS-25") == (130, 0) and await stock("DAL-TOOR-25") == (39, 0)


async def test_suspiciously_cheap_rate_needs_manager(ctx):
    r = await execute(ctx, "receive_stock", {"product": "basmati", "quantity": 10, "unit_cost": 100})
    assert "94% lower than the last purchase" in r["needs_manager_approval"]
    assert "typo" in r["needs_manager_approval"]


async def test_buying_above_selling_price_needs_manager(ctx):
    r = await execute(ctx, "receive_stock", {"product": "biscuit", "quantity": 10, "unit_cost": 500})  # sells at 480
    assert "not below our selling price of Rs 480" in r["needs_manager_approval"]
