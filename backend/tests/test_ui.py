import httpx
import pytest

from app.main import app
from app.tools import execute
from tests.conftest import as_user, user_says
from tests.test_flow import stock




# ------------------------------------------------------------ receiving stock

async def test_receive_stock_by_voice(ctx):
    await user_says(ctx, "50 bag chawal aaya Shree Traders se")
    r = await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50, "unit_cost": 1750, "supplier": "Shree Traders"})
    assert r["status"] == "needs_confirmation" and "Add 50 bag Basmati Rice" in r["read_back"] and "needs_manager_approval" not in r
    assert await stock("RICE-BAS-25") == (80, 0)
    await user_says(ctx, "haan")
    r = await execute(ctx, "confirm_action", {})
    assert r["status"] == "committed" and await stock("RICE-BAS-25") == (130, 0)


async def test_large_receipt_needs_manager(ctx):
    r = await execute(ctx, "receive_stock", {"product": "ghee", "quantity": 30, "unit_cost": 7400})  # Rs 2,22,000
    assert "above the Rs 2,00,000 limit" in r["needs_manager_approval"]


# ------------------------------------------------------------ tap-to-do

async def test_form_draft_then_tap_confirm(api):
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "create_shipment",
                                              "args": {"order_ref": "4521", "items": [{"quantity": 20}]}})).json()
    assert r["result"]["status"] == "needs_confirmation"
    assert r["events"][0]["type"] == "pending_action" and r["events"][0]["status"] == "draft"
    sid = r["session_id"]

    # No spoken yes needed: the tap is the confirmation.
    c = (await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": sid})).json()
    assert c["result"]["status"] == "committed" and c["result"]["shipment_status"] == "dispatched"
    assert await stock("BISC-GLU") == (100, 0)

    mine = (await api.get("/api/shipments", params={"created_by": 1})).json()
    assert [s["shipment_id"] for s in mine] == [c["result"]["shipment_id"]]
    assert (await api.get("/api/shipments", params={"created_by": 2})).json()[0]["shipment_id"] == c["result"]["shipment_id"]  # own only


async def test_tap_confirm_still_goes_through_rules(api):
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "create_shipment", "args": {
        "order_ref": "4522", "items": [{"product": "basmati", "quantity": 20}, {"product": "oil", "quantity": 10}]}})).json()
    c = (await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": r["session_id"]})).json()
    assert c["result"]["status"] == "sent_for_approval"
    reqs = (await api.get("/api/pending-actions", params={"employee_id": 1, "status": "awaiting_approval"})).json()
    assert len(reqs) == 1 and reqs[0]["approval"]["status"] == "pending"


async def test_tap_cancel(api):
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock",
                                              "args": {"product": "atta", "quantity": 10, "unit_cost": 345}})).json()
    c = (await api.post("/api/ui/cancel", json={"employee_id": 1, "session_id": r["session_id"]})).json()
    assert c["result"]["status"] == "cancelled" and await stock("ATTA-10") == (150, 0)


async def test_screen_cannot_call_confirm_as_a_tool(api):
    r = await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "confirm_action", "args": {}})
    assert r.status_code == 400


async def test_session_belongs_to_one_employee(api):
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock",
                                              "args": {"product": "atta", "quantity": 10, "unit_cost": 345}})).json()
    async with as_user(2) as sunita:
        c = await sunita.post("/api/ui/confirm", json={"session_id": r["session_id"]})
    assert c.status_code == 403


async def test_open_orders_show_what_is_left(api):
    await api.post("/api/ui/confirm", json={"employee_id": 1, "session_id": (await api.post("/api/ui/tool", json={
        "employee_id": 1, "tool": "create_shipment", "args": {"order_ref": "4521", "items": [{"quantity": 20}]}})).json()["session_id"]})
    orders = {o["order_ref"]: o for o in (await api.get("/api/orders", params={"open_only": True})).json()}
    assert orders["4521"]["lines"][0]["remaining"] == 40 and orders["4521"]["status"] == "partial"


async def test_screen_returns_only_challan_events(api):
    r = (await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock",
                                              "args": {"product": "atta", "quantity": 10, "unit_cost": 345}})).json()
    assert [e["type"] for e in r["events"]] == ["pending_action"]
