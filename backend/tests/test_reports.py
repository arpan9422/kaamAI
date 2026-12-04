"""Manager quick-query tools."""

from app.tools import execute
from tests.conftest import member, user_says


async def test_today_summary(ctx):
    await user_says(ctx, "4521 ke 40 bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    r = await execute(ctx, "get_today_summary", {})
    assert r["shipments_dispatched"] == 1 and r["dispatched_value"] == "Rs 19,200"
    assert r["low_stock_items"] == 2 and r["approvals_waiting"] == 0


async def test_low_stock(ctx):
    r = await execute(ctx, "get_low_stock", {"below": 20})
    assert [(i["name"], i["available"]) for i in r["items"]] == [("Cow Ghee 15 kg tin", 5), ("Milk Powder 1 kg (carton of 12)", 15)]


async def test_pending_approvals(ctx):
    await user_says(ctx, "4522 poora bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4522", "items": [
        {"product": "basmati", "quantity": 20}, {"product": "sunflower oil", "quantity": 10}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    r = await execute(ctx, "get_pending_approvals", {})
    assert r["count"] == 1 and r["requests"][0]["requested_by"] == "Ramesh Yadav"


async def test_money_owed_both_ways(ctx):
    ctx.member = await member(3)  # the whole book needs see_money
    r = await execute(ctx, "get_money_owed", {"who": "customers"})
    assert r["total"] == "Rs 1,11,000" and r["parties"][0] == {"name": "Gupta Wholesale", "amount": "Rs 64,000"}
    r = await execute(ctx, "get_money_owed", {"who": "suppliers"})
    assert r["total"] == "Rs 1,25,000" and r["parties"][0]["name"] == "Shree Traders"
