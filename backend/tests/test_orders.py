"""create_order: drafted, read back, saved only on approval, and the order number
comes from the database (never from the assistant)."""

import uuid

from sqlalchemy import select

from app import approvals
from app.db import SessionLocal
from app.models import SalesOrder
from app.session_state import SessionState
from app.tools import ToolContext, execute
from tests.conftest import member, user_says

MANAGER_ID = 3


async def order(ref: str) -> SalesOrder | None:
    async with SessionLocal() as db:
        return await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == ref))


async def test_employee_order_goes_to_manager_then_gets_a_number(ctx):
    await user_says(ctx, "sharma trader ke liye 60 glucose biscuit ka naya order")
    r = await execute(ctx, "create_order", {"customer": "sharma trader",
                                            "items": [{"product": "glucose biscuit", "quantity": 60}]})
    assert r["status"] == "needs_confirmation"
    assert "Sharma Traders" in r["read_back"] and "Pune" in r["read_back"]  # usual city
    assert "manager" in r["needs_manager_approval"]
    assert "never make one up" in r["instruction"]

    await user_says(ctx, "haan")
    sent = await execute(ctx, "confirm_action", {})
    assert sent["status"] == "sent_for_approval"
    assert "order_ref" not in sent  # no number before it exists
    assert await order("4531") is None

    [task] = [t for t in await approvals.list_approvals() if "New order" in t["summary"]]
    d = await approvals.decide(task["id"], approver=await member(MANAGER_ID), approve=True)
    assert d["status"] == "approved"
    saved = await order("4531")  # seed goes up to 4530
    assert saved and saved.customer == "Sharma Traders" and saved.lines[0].quantity == 60

    # ...and it can now be dispatched against.
    await user_says(ctx, "4531 dispatch karo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4531", "items": [{"quantity": 60}]})
    assert r["status"] == "needs_confirmation"


async def test_manager_order_is_saved_directly():
    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(MANAGER_ID)
    heard = {"text": ""}
    mgr = ToolContext(session_id=state.session_id, employee_id=MANAGER_ID, state=state,
                      user_utterance=lambda: heard["text"])
    r = await execute(mgr, "create_order", {"customer": "Patil Kirana", "destination": "Nashik",
                                            "items": [{"product": "basmati", "quantity": 5}]})
    assert "needs_manager_approval" not in r
    await state.next_turn()
    heard["text"] = "yes"
    done = await execute(mgr, "confirm_action", {})
    assert done["status"] == "committed" and done["order_ref"] == "4531"
    assert "Order 4531 saved" in done["message"]


async def test_unknown_customer_is_asked_about_first(ctx):
    await user_says(ctx, "Gupta Enterprises ke liye 10 bag atta")
    r = await execute(ctx, "create_order", {"customer": "Gupta Enterprises", "destination": "Pune",
                                            "items": [{"product": "atta", "quantity": 10}]})
    assert r["status"] == "needs_clarification"

    r = await execute(ctx, "create_order", {"customer": "Gupta Enterprises", "destination": "Pune",
                                            "new_customer": True, "items": [{"product": "atta", "quantity": 10}]})
    assert r["status"] == "needs_confirmation"
    assert "(new customer)" in r["read_back"] and "new customer" in r["needs_manager_approval"]


async def test_new_customer_needs_a_city(ctx):
    await user_says(ctx, "naya order")
    r = await execute(ctx, "create_order", {"customer": "Gupta Enterprises", "new_customer": True,
                                            "items": [{"product": "atta", "quantity": 10}]})
    assert r["status"] == "needs_clarification" and "city" in r["question"]


async def test_unit_word_is_not_a_product(ctx):
    await user_says(ctx, "sharma ka order 40 cartons")
    r = await execute(ctx, "create_order", {"customer": "Sharma Traders", "items": [{"product": "cartons", "quantity": 40}]})
    assert r["status"] == "needs_clarification"
