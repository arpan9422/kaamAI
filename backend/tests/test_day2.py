import uuid

import pytest
from sqlalchemy import func, select, update

from app import approvals, events
from app.db import SessionLocal
from app.models import Inventory, LedgerEntry, PendingAction, Product, Shipment
from app.rules.engine import outstanding
from app.session_state import SessionState
from app.tools import ToolContext, execute
from tests.conftest import member, user_says
from tests.test_flow import stock

MANAGER_ID = 3


async def say_and_confirm(ctx, text="haan"):
    await user_says(ctx, text)
    return await execute(ctx, "confirm_action", {})


async def shipments() -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(Shipment))


async def balance(party: str):
    async with SessionLocal() as db:
        return await outstanding(db, party)


# ------------------------------------------------------------ exception detection

async def test_repeat_dispatch_is_blocked_as_duplicate(ctx):
    await user_says(ctx, "4521 ke 40 cartons bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    assert (await say_and_confirm(ctx))["status"] == "committed"

    await user_says(ctx, "4521 ke 40 cartons bhejo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    assert r["status"] == "blocked" and r["reason"] == "duplicate" and "shipment 1" in r["error"]


async def test_more_than_ordered_is_blocked(ctx):
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 70}]})
    assert r["reason"] == "over_order" and "only 60" in r["error"]


async def test_product_not_on_order_is_blocked(ctx):
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"product": "chawal", "quantity": 5}]})
    assert r["reason"] == "not_on_order"


async def test_uncertain_quantity_asks_instead_of_drafting(ctx):
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}],
                                               "uncertain_fields": ["quantity"]})
    assert r["status"] == "needs_clarification" and r["uncertain_fields"] == ["quantity"]
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(PendingAction)) == 0


# ------------------------------------------------------------ approvals

async def test_high_value_dispatch_waits_for_manager_then_commits(ctx):
    await user_says(ctx, "4522 poora dispatch karo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4522", "items": [
        {"product": "basmati", "quantity": 20}, {"product": "sunflower oil", "quantity": 10}]})
    assert "above the Rs 50,000 limit" in r["needs_manager_approval"]

    r = await say_and_confirm(ctx)
    assert r["status"] == "sent_for_approval"
    assert await shipments() == 0 and await stock("RICE-BAS-25") == (80, 0)

    pending = await approvals.list_approvals()
    assert len(pending) == 1 and pending[0]["requested_by"] == "Ramesh Yadav"

    with pytest.raises(approvals.ApprovalError):
        await approvals.decide(pending[0]["id"], approver=await member(1), approve=True)  # not a manager

    d = await approvals.decide(pending[0]["id"], approver=await member(MANAGER_ID), approve=True)
    assert d["status"] == "approved" and d["result"]["shipment_status"] == "dispatched"
    assert await stock("RICE-BAS-25") == (60, 0) and await stock("OIL-SUN-15") == (60, 0)
    assert await balance("Patil Kirana Stores") == 12000 + 61500  # opening + this sale

    with pytest.raises(approvals.ApprovalError):  # can't decide twice
        await approvals.decide(pending[0]["id"], approver=await member(MANAGER_ID), approve=False)


async def test_restricted_item_rejected_by_manager(ctx):
    await user_says(ctx, "4525 ka 5 tin ghee bhejo")
    r = await execute(ctx, "create_shipment", {"order_ref": "4525", "items": [{"product": "ghee", "quantity": 5}]})
    assert "Ghee is a high-value item" in r["needs_manager_approval"]
    await say_and_confirm(ctx)
    [task] = await approvals.list_approvals()
    d = await approvals.decide(task["id"], approver=await member(MANAGER_ID), approve=False)
    assert d["status"] == "rejected"
    assert await stock("GHEE-15") == (5, 0) and await shipments() == 0


async def test_manager_does_not_need_approval():
    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(MANAGER_ID)
    heard = {"text": ""}
    mgr = ToolContext(session_id=state.session_id, employee_id=MANAGER_ID, state=state,
                      user_utterance=lambda: heard["text"])
    r = await execute(mgr, "create_shipment", {"order_ref": "4522", "items": [
        {"product": "basmati", "quantity": 20}, {"product": "sunflower oil", "quantity": 10}]})
    assert "needs_manager_approval" not in r
    await state.next_turn()
    heard["text"] = "yes"
    assert (await execute(mgr, "confirm_action", {}))["status"] == "committed"


# ------------------------------------------------------------ ledger

async def test_payment_rules_and_balance(ctx):
    r = await execute(ctx, "record_payment", {"party": "Sharma ji", "amount": 40000})
    assert r["reason"] == "over_payment"  # owes only 35,000

    await user_says(ctx, "Sharma Traders se 10000 cash mila")
    r = await execute(ctx, "record_payment", {"party": "sharma traders", "amount": 10000, "mode": "cash"})
    assert r["status"] == "needs_confirmation" and "needs_manager_approval" not in r
    r = await say_and_confirm(ctx)
    assert r["status"] == "committed" and "25,000 still outstanding" in r["message"]

    await user_says(ctx, "Gupta se 30000 UPI")
    r = await execute(ctx, "record_payment", {"party": "Gupta", "amount": 30000, "mode": "upi"})
    assert "above the Rs 25,000 limit" in r["needs_manager_approval"]


async def test_expense_checks(ctx):
    r = await execute(ctx, "record_expense", {"category": "party", "amount": 500})
    assert r["reason"] == "invalid_category"
    await user_says(ctx, "1200 ka diesel dala")
    await execute(ctx, "record_expense", {"category": "fuel", "amount": 1200, "paid_to": "HP pump"})
    assert (await say_and_confirm(ctx))["status"] == "committed"
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.type == "expense")) == 1


async def test_get_balance(ctx):
    r = await execute(ctx, "get_balance", {"party": "gupta wholesale"})
    assert r["party"] == "Gupta Wholesale" and r["outstanding"] == "64000.00"


# ------------------------------------------------------------ batches and corrections

async def test_one_yes_confirms_a_batch(ctx):
    await user_says(ctx, "4523 ka atta dispatch karo aur Gupta se 5000 cash bhi mila")
    await execute(ctx, "create_shipment", {"order_ref": "4523", "items": [{"product": "atta", "quantity": 50}]})
    r = await execute(ctx, "record_payment", {"party": "Gupta Wholesale", "amount": 5000})
    assert len(r["batch"]) == 2
    r = await say_and_confirm(ctx)
    assert r["status"] == "committed" and len(r["results"]) == 2
    assert await stock("ATTA-10") == (100, 0)
    assert await balance("Gupta Wholesale") == 64000 + 21000 - 5000


async def test_batch_is_all_or_nothing(ctx):
    await user_says(ctx, "4523 atta aur 4524 cheeni dono bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4523", "items": [{"product": "atta", "quantity": 50}]})
    await execute(ctx, "create_shipment", {"order_ref": "4524", "items": [{"product": "cheeni", "quantity": 15}]})
    async with SessionLocal() as db, db.begin():  # sugar stock drops before the yes
        pid = await db.scalar(select(Product.id).where(Product.sku == "SUGAR-50"))
        await db.execute(update(Inventory).where(Inventory.product_id == pid).values(on_hand=5))
    r = await say_and_confirm(ctx)
    assert r["status"] == "blocked" and "Nothing in this batch was saved" in r["note"]
    assert await stock("ATTA-10") == (150, 0) and await shipments() == 0
    async with SessionLocal() as db:
        statuses = (await db.scalars(select(PendingAction.status))).all()
    assert statuses == ["draft", "draft"]


async def test_voice_correction_amends_the_draft(ctx):
    await user_says(ctx, "4521 ke 40 cartons bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    await user_says(ctx, "iska quantity 35 kar do")
    r = await execute(ctx, "amend_pending_action", {"quantity": 35})
    assert r["status"] == "needs_confirmation" and "35 carton" in r["read_back"] and "40 carton" in r["amended_from"]
    assert (await say_and_confirm(ctx))["status"] == "committed"
    assert await stock("BISC-GLU") == (85, 0)


async def test_same_turn_redraft_replaces_instead_of_batching(ctx):
    await user_says(ctx, "4521 ke 40... nahi 45 cartons bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 45}]})
    assert "batch" not in r
    await say_and_confirm(ctx)
    assert await stock("BISC-GLU") == (75, 0) and await shipments() == 1


async def test_activity_is_published_for_the_dashboard(ctx):
    q = events.subscribe(1)
    try:
        await execute(ctx, "check_stock", {"product": "chawal"})
        ev = q.get_nowait()
        assert ev["type"] == "activity" and ev["tool"] == "check_stock" and ev["status"] == "ok"
    finally:
        events.unsubscribe(q)


async def test_unit_word_is_not_a_product(ctx):
    r = await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"product": "cartons", "quantity": 45}]})
    assert r["status"] == "needs_confirmation" and "Glucose Biscuits" in r["read_back"]


async def test_spoken_product_prefers_the_order_line(ctx):
    r = await execute(ctx, "create_shipment", {"order_ref": "4522", "items": [{"product": "tel", "quantity": 10}]})
    assert r["status"] == "needs_confirmation" and "Sunflower Oil" in r["read_back"]
