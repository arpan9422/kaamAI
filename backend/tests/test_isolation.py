"""Stores never see each other's data.

Store 1 (Pune) and store 2 (Nashik) are seeded with the same SKUs and even the same order
number (4521), so any query that forgets the store would show the wrong stock, the wrong
order or the wrong customer. Every screen and every voice tool is checked from both sides.
"""

import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Inventory, LedgerEntry, Product, SalesOrder
from app.session_state import SessionState
from app.tenancy import NoStoreError, set_store, store_scope, unscoped
from app.tools import ToolContext, execute
from tests.conftest import as_user, member, user_says

ANIL, MEERA, RAJU = 3, 5, 6


@pytest.fixture
async def nashik():
    """Meera, the Nashik owner, signed in to her store."""
    async with as_user(MEERA, 2) as c:
        yield c


async def store2_ctx(employee_id: int = RAJU) -> ToolContext:
    set_store(2)
    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(employee_id=employee_id)
    heard = {"text": ""}
    c = ToolContext(session_id=state.session_id, employee_id=employee_id, state=state,
                    user_utterance=lambda: heard["text"], member=await member(employee_id, 2))
    c.extra["heard"] = heard
    return c


# ---------------------------------------------------------------- screens

async def test_inventory_and_orders_are_per_store(mgr_api, nashik):
    pune = {i["sku"]: i["on_hand"] for i in (await mgr_api.get("/api/inventory")).json()}
    nsk = {i["sku"]: i["on_hand"] for i in (await nashik.get("/api/inventory")).json()}
    assert pune["BISC-GLU"] == 120 and nsk["BISC-GLU"] == 30
    assert len(nsk) == 5 and len(pune) > 5

    pune_orders = {o["order_ref"]: o["customer"] for o in (await mgr_api.get("/api/orders")).json()}
    nsk_orders = {o["order_ref"]: o["customer"] for o in (await nashik.get("/api/orders")).json()}
    assert nsk_orders == {"4521": "Nashik Kirana Bhandar"}
    assert pune_orders["4521"] != "Nashik Kirana Bhandar"


async def test_money_screens_are_per_store(mgr_api, nashik):
    nsk = (await nashik.get("/api/balances")).json()
    assert [b["party"] for b in nsk] == ["Nashik Kirana Bhandar"]
    assert "Nashik Kirana Bhandar" not in [b["party"] for b in (await mgr_api.get("/api/balances")).json()]
    for path in ("/api/payables", "/api/purchases"):
        r = await nashik.get(path)
        assert r.status_code == 200 and not r.json() or r.json() in ([], {"parties": [], "total": "0"}), path
    assert (await nashik.get("/api/pnl")).status_code == 200


async def test_team_and_people_are_per_store(mgr_api, nashik):
    assert {p["name"] for p in (await nashik.get("/api/team")).json()} == {"Meera Kulkarni", "Raju Pawar"}
    assert "Meera Kulkarni" not in {p["name"] for p in (await mgr_api.get("/api/team")).json()}
    assert {e["name"] for e in (await nashik.get("/api/employees")).json()} == {"Meera Kulkarni", "Raju Pawar"}
    # Another store's membership or position can't be touched by id.
    pune_member = (await mgr_api.get("/api/team")).json()[0]["membership_id"]
    assert (await nashik.post(f"/api/team/{pune_member}", json={"action": "revoke"})).status_code == 404
    pune_pos = (await mgr_api.get("/api/positions")).json()["positions"][1]["id"]
    assert (await nashik.delete(f"/api/positions/{pune_pos}")).status_code == 404


async def test_activity_and_approvals_stay_in_their_store(ctx, mgr_api, nashik):
    await user_says(ctx, "4522 poora dispatch karo")
    await execute(ctx, "create_shipment", {"order_ref": "4522", "items": [
        {"product": "basmati", "quantity": 20}, {"product": "sunflower oil", "quantity": 10}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    assert len((await mgr_api.get("/api/approvals")).json()) == 1
    assert (await nashik.get("/api/approvals")).json() == []
    assert (await nashik.get("/api/activity")).json() == []
    [task] = (await mgr_api.get("/api/approvals")).json()
    assert (await nashik.post(f"/api/approvals/{task['id']}/decision", json={"approve": True})).status_code in (404, 409)


async def test_uploads_are_per_store(api, nashik, tmp_path, monkeypatch):
    from app import bills

    monkeypatch.setattr(bills, "upload_dir", lambda: tmp_path)
    up = (await api.post("/api/uploads", files={"file": ("bill.png", b"\x89PNGfake", "image/png")})).json()
    assert (await api.get(f"/api/uploads/{up['id']}")).status_code == 200
    assert (await nashik.get(f"/api/uploads/{up['id']}")).status_code == 404


# ---------------------------------------------------------------- voice tools

async def test_voice_tools_see_only_their_store():
    c = await store2_ctx()
    r = await execute(c, "check_stock", {"product": "parle wala"})
    assert r["available_total"] == 30
    r = await execute(c, "get_order", {"order_ref": "4521"})
    assert r["customer"] == "Nashik Kirana Bhandar"
    r = await execute(c, "check_stock", {"product": "OIL-MUS-15"})  # Pune stocks it, Nashik doesn't
    assert r.get("product", {}).get("sku") != "OIL-MUS-15"
    r = await execute(c, "get_balance", {"party": "Gupta Wholesale"})  # a Pune customer
    assert "64,000" not in str(r)


async def test_dispatch_in_one_store_leaves_the_other_alone():
    c = await store2_ctx()
    await user_says(c, "4521 ke 10 carton bhejo")
    await execute(c, "create_shipment", {"order_ref": "4521", "items": [{"product": "biscuit", "quantity": 10}]})
    await user_says(c, "haan")
    assert (await execute(c, "confirm_action", {}))["status"] == "committed"
    with unscoped():
        async with SessionLocal() as db:
            rows = (await db.execute(select(Inventory.store_id, Inventory.on_hand).join(Product)
                                     .where(Product.sku == "BISC-GLU"))).all()
    assert dict(rows) == {1: 120, 2: 20}


async def test_new_order_numbers_count_per_store():
    c = await store2_ctx(MEERA)
    await user_says(c, "naya order Nashik Kirana ke liye 5 bag basmati")
    r = await execute(c, "create_order", {"customer": "Nashik Kirana Bhandar", "destination": "Nashik",
                                          "items": [{"product": "basmati", "quantity": 5}]})
    await user_says(c, "haan")
    r = await execute(c, "confirm_action", {})
    assert r["status"] == "committed"
    with store_scope(2):
        async with SessionLocal() as db:
            refs = set((await db.scalars(select(SalesOrder.order_ref))).all())
    assert len(refs) == 2 and "4521" in refs


# ---------------------------------------------------------------- the guard itself

async def test_store_data_without_a_store_is_refused():
    set_store(None)
    async with SessionLocal() as db:
        with pytest.raises(NoStoreError):
            await db.scalar(select(Product).limit(1))
        with pytest.raises(NoStoreError):
            await db.scalar(select(LedgerEntry.amount).limit(1))  # column-only select
        with pytest.raises(NoStoreError):
            await db.scalar(select(SalesOrder.order_ref).join(Inventory, Inventory.product_id == SalesOrder.id))
    with unscoped():
        async with SessionLocal() as db:
            assert len((await db.scalars(select(Product.store_id).distinct())).all()) == 2


async def test_column_selects_and_joins_are_scoped():
    with store_scope(2):
        async with SessionLocal() as db:
            skus = (await db.scalars(select(Product.sku))).all()
            joined = (await db.execute(select(Product.sku, Inventory.on_hand).join(Inventory))).all()
            parties = (await db.scalars(select(LedgerEntry.party).distinct())).all()
    assert len(skus) == 5 and len(joined) == 5 and parties == ["Nashik Kirana Bhandar"]
