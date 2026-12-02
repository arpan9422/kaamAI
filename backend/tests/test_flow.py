from sqlalchemy import func, select

from app.confirm import is_affirmative
from app.db import SessionLocal
from app.models import AuditEvent, Inventory, Product, SalesOrder, Shipment
from app.resolve import resolve_product
from app.tools import execute
from tests.conftest import user_says


async def stock(sku: str) -> tuple[int, int]:
    async with SessionLocal() as db:
        inv = await db.scalar(select(Inventory).join(Product).where(Product.sku == sku))
        return inv.on_hand, inv.reserved


# ------------------------------------------------------------ resolution

async def test_resolves_floor_names():
    async with SessionLocal() as db:
        for spoken, sku in [("chawal", "RICE-BAS-25"), ("तांदूळ", "RICE-BAS-25"),
                            ("parle wala", "BISC-GLU"), ("sarson ka tel", "OIL-MUS-15"),
                            ("cheeni", "SUGAR-50"), ("गुड़", "JAGGERY-30")]:
            res = await resolve_product(db, spoken)
            assert res.product and res.product.sku == sku, spoken


async def test_vague_name_is_ambiguous():
    async with SessionLocal() as db:
        res = await resolve_product(db, "dal")
        assert res.product is None and len(res.candidates) >= 2


def test_affirmative_detection():
    for yes in ["haan", "haan ji kar do", "हाँ", "ho", "होय", "yes confirm", "theek hai"]:
        assert is_affirmative(yes), yes
    for no in ["nahi", "nahi ruko", "नहीं", "नको", "", "40 cartons Pune"]:
        assert not is_affirmative(no), no


# ------------------------------------------------------------ demo command

async def test_dispatch_needs_read_back_and_spoken_yes(ctx):
    await user_says(ctx, "Order 4521 ke 40 cartons Pune dispatch karo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    assert r["status"] == "needs_confirmation"
    assert "40 carton Glucose Biscuits" in r["read_back"] and "Pune" in r["read_back"]
    assert await stock("BISC-GLU") == (120, 0)  # nothing written yet

    # Model tries to confirm in the same turn, before reading back.
    r2 = await execute(ctx, "confirm_action", {})
    assert r2["reason"] == "not_read_back"

    await user_says(ctx, "nahi ruko")
    r3 = await execute(ctx, "confirm_action", {})
    assert r3["reason"] == "no_spoken_yes"

    await user_says(ctx, "haan theek hai")
    r4 = await execute(ctx, "confirm_action", {})
    assert r4["status"] == "committed" and r4["shipment_status"] == "dispatched"
    assert await stock("BISC-GLU") == (80, 0)

    # Confirming again is idempotent: no second shipment.
    await user_says(ctx, "haan")
    r5 = await execute(ctx, "confirm_action", {"pending_action_id": r["pending_action_id"]})
    assert r5["status"] == "blocked"
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Shipment)) == 1
        order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == "4521"))
        assert order.status == "partial"  # 40 of 60 shipped
        assert await db.scalar(select(func.count()).select_from(AuditEvent)) == 5


async def test_insufficient_stock_is_blocked(ctx):
    await user_says(ctx, "order 4525 ka ghee bhejo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4525", "items": [{"product": "ghee", "quantity": 8}]})
    assert r["status"] == "blocked" and r["available"] == 5


async def test_cancel_discards_draft(ctx):
    await user_says(ctx, "20 bag chawal Nashik bhejo")
    await execute(ctx, "create_shipment", {"destination": "Nashik", "items": [{"product": "chawal", "quantity": 20}]})
    await user_says(ctx, "nahi cancel karo")
    r = await execute(ctx, "cancel_action", {})
    assert r["status"] == "cancelled"
    await user_says(ctx, "haan")
    assert (await execute(ctx, "confirm_action", {}))["status"] == "blocked"
    assert await stock("RICE-BAS-25") == (80, 0)


async def test_pack_then_dispatch_then_deliver(ctx):
    await user_says(ctx, "order 4523 ka 50 bag atta pack karo")
    await execute(ctx, "create_shipment", {"order_ref": "4523", "dispatch_now": False,
                                           "items": [{"product": "atta", "quantity": 50}]})
    await user_says(ctx, "ho")
    r = await execute(ctx, "confirm_action", {})
    assert r["shipment_status"] == "created"
    assert await stock("ATTA-10") == (150, 50)

    # "isko dispatch karo" -> no shipment id, uses the last one in this conversation
    await execute(ctx, "update_dispatch_status", {"status": "dispatched"})
    await user_says(ctx, "haan")
    r = await execute(ctx, "confirm_action", {})
    assert r["shipment_status"] == "dispatched"
    assert await stock("ATTA-10") == (100, 0)

    await execute(ctx, "record_delivery", {"outcome": "delivered", "remarks": "Gupta ji ne liya"})
    await user_says(ctx, "yes")
    r = await execute(ctx, "confirm_action", {})
    assert r["shipment_status"] == "delivered"


async def test_ambiguous_product_asks(ctx):
    r = await execute(ctx, "check_stock", {"product": "dal"})
    assert r["status"] == "needs_clarification" and r["candidates"]
