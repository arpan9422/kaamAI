"""SOP search, undo and analytics."""

import hashlib
import math
import uuid
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app import knowledge
from app.db import SessionLocal
from app.main import app
from app.models import Product, Shipment
from app.pnl import profit_and_loss
from app.rules.engine import outstanding, payable
from app.session_state import SessionState
from app.tools import ToolContext, execute
from tests.conftest import user_says
from tests.test_flow import stock

MANAGER_ID = 3
SOPS = Path(__file__).resolve().parent.parent / "seed" / "sops"


async def fake_embed(texts: list[str], task: str) -> list[list[float]]:
    """Offline stand-in for Gemini embeddings: hashed bag of words."""
    out = []
    for t in texts:
        v = [0.0] * 256
        for w in t.lower().replace("?", " ").split():
            v[int(hashlib.md5(w.strip(".,").encode()).hexdigest(), 16) % 256] += 1
        n = math.sqrt(sum(x * x for x in v)) or 1
        out.append([x / n for x in v])
    return out


@pytest.fixture
def offline_embeddings(monkeypatch):
    monkeypatch.setattr(knowledge, "embedder", fake_embed)
    # Bag-of-words scores run lower than Gemini's; the real cutoff is tuned for Gemini.
    monkeypatch.setattr(knowledge, "MIN_SCORE", 0.15)




async def manager_ctx():
    state = SessionState(f"test-{uuid.uuid4().hex[:8]}")
    await state.init(MANAGER_ID)
    heard = {"text": ""}
    c = ToolContext(session_id=state.session_id, employee_id=MANAGER_ID, state=state, user_utterance=lambda: heard["text"])
    c.extra["heard"] = heard
    return c


async def says_yes(c):
    await c.state.next_turn()
    c.extra["heard"]["text"] = "haan"
    return await execute(c, "confirm_action", {})


# ------------------------------------------------------------ SOP search

def test_markdown_is_split_by_section():
    title, passages = knowledge.split_passages((SOPS / "damaged-goods.md").read_text(encoding="utf-8"))
    assert title == "Damaged and Short Goods SOP" and len(passages) == 5
    assert passages[0].section == "1. When damage is found at receiving"


async def test_sop_search_finds_the_right_section(ctx, offline_embeddings):
    async with SessionLocal() as db, db.begin():
        for f in SOPS.glob("*.md"):
            await knowledge.ingest(db, text=f.read_text(encoding="utf-8"), filename=f.name)
    r = await execute(ctx, "search_sops", {"question": "cheque bounces what to do with cheques"})
    assert r["found"] and r["passages"][0]["source"] == "Cash and Payments SOP"
    assert r["passages"][0]["section"] == "3. Cheques"
    r = await execute(ctx, "search_sops", {"question": "zzqx plutonium recipe"})
    assert r["found"] is False and "do not cover" in r["instruction"]


async def test_only_managers_upload_sops(api, mgr_api, offline_embeddings):
    files = {"file": ("returns.md", b"# Returns SOP\n\n## 1. Window\nCustomers may return sealed goods within 7 days.", "text/markdown")}
    # An employee can't, even when claiming to be the manager.
    assert (await api.post("/api/sops", files=files, data={"employee_id": str(MANAGER_ID)})).status_code == 403
    r = await mgr_api.post("/api/sops", files=files)
    assert r.json() == {"slug": "returns", "title": "Returns SOP", "passages": 1}
    assert [d["title"] for d in (await api.get("/api/sops")).json()] == ["Returns SOP"]


# ------------------------------------------------------------ undo

async def dispatch_4521(ctx, qty=40):
    await user_says(ctx, f"4521 ke {qty} bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": qty}]})
    await user_says(ctx, "haan")
    return await execute(ctx, "confirm_action", {})


async def test_employees_cannot_undo(ctx):
    await dispatch_4521(ctx)
    assert (await execute(ctx, "undo_transaction", {"shipment_id": 1}))["reason"] == "not_permitted"


async def test_undo_dispatch_puts_back_stock_and_money(ctx):
    async with SessionLocal() as db:
        owed_before = await outstanding(db, "Sharma Traders")
    r = await dispatch_4521(ctx)
    assert await stock("BISC-GLU") == (80, 0)

    mgr = await manager_ctx()
    d = await execute(mgr, "undo_transaction", {"shipment_id": r["shipment_id"], "reason": "wrong quantity"})
    assert "put 40 carton Glucose Biscuits" in d["read_back"] and "reverse the Rs 19,200 charged to Sharma Traders" in d["read_back"]
    assert (await says_yes(mgr))["status"] == "committed"

    assert await stock("BISC-GLU") == (120, 0)
    async with SessionLocal() as db:
        assert await outstanding(db, "Sharma Traders") == owed_before
        assert (await db.get(Shipment, r["shipment_id"])).status == "cancelled"
        assert Decimal((await profit_and_loss(db, "today"))["sales"]) == 0
    again = await execute(mgr, "undo_transaction", {"shipment_id": r["shipment_id"]})
    assert again["reason"] == "already_reversed"


async def test_delivered_shipments_cannot_be_undone(ctx):
    r = await dispatch_4521(ctx)
    await execute(ctx, "record_delivery", {"outcome": "delivered"})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})
    mgr = await manager_ctx()
    out = await execute(mgr, "undo_transaction", {"shipment_id": r["shipment_id"]})
    # The latest action on it is the delivery: undoing that is allowed; the shipment itself is not.
    assert out["status"] == "needs_confirmation" and "back to 'on the way'" in out["read_back"]


async def test_undo_payment(ctx):
    await user_says(ctx, "Sharma se 10000 mila")
    await execute(ctx, "record_payment", {"party": "Sharma Traders", "amount": 10000})
    r = await says_yes(ctx)
    mgr = await manager_ctx()
    async with SessionLocal() as db:
        from app.models import PendingAction
        pa = await db.scalar(select(PendingAction).where(PendingAction.kind == "record_payment"))
    await execute(mgr, "undo_transaction", {"pending_action_id": pa.id})
    await says_yes(mgr)
    async with SessionLocal() as db:
        assert await outstanding(db, "Sharma Traders") == 35000
    assert r["status"] == "committed"


async def test_undo_stock_receipt_restores_cost_and_supplier_account(ctx):
    async with SessionLocal() as db:
        before_cost = (await db.scalar(select(Product).where(Product.sku == "RICE-BAS-25"))).avg_cost
        before_owed = await payable(db, "Shree Traders")
    await user_says(ctx, "50 bag chawal aaya")
    await execute(ctx, "receive_stock", {"product": "chawal", "quantity": 50, "unit_cost": 1750, "supplier": "Shree Traders"})
    await says_yes(ctx)
    mgr = await manager_ctx()
    await execute(mgr, "undo_transaction", {})  # latest saved action
    assert (await says_yes(mgr))["status"] == "committed"
    assert await stock("RICE-BAS-25") == (80, 0)
    async with SessionLocal() as db:
        assert (await db.scalar(select(Product).where(Product.sku == "RICE-BAS-25"))).avg_cost == before_cost
        assert await payable(db, "Shree Traders") == before_owed


async def test_cannot_undo_receipt_after_stock_went_out(ctx):
    await user_says(ctx, "10 tin ghee aaya")
    await execute(ctx, "receive_stock", {"product": "ghee", "quantity": 10, "unit_cost": 7300, "supplier": "Amul Depot"})
    await says_yes(ctx)
    mgr = await manager_ctx()
    # 15 tins now; a manager sends 8 for order 4525, leaving 7 (< the 10 received).
    await execute(mgr, "create_shipment", {"order_ref": "4525", "items": [{"product": "ghee", "quantity": 8}]})
    await says_yes(mgr)
    async with SessionLocal() as db:
        from app.models import PendingAction
        receipt = await db.scalar(select(PendingAction).where(PendingAction.kind == "receive_stock"))
    r = await execute(mgr, "undo_transaction", {"pending_action_id": receipt.id})
    assert r["reason"] == "cannot_undo" and "partly gone out" in r["error"]


# ------------------------------------------------------------ analytics

async def test_analytics_counts_saves_blocks_and_channels(ctx, api, mgr_api):
    await dispatch_4521(ctx)
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})  # duplicate -> blocked
    await api.post("/api/ui/tool", json={"employee_id": 1, "tool": "receive_stock", "new_request": True,
                                         "args": {"product": "atta", "quantity": 5, "unit_cost": 345}})
    assert (await api.get("/api/analytics")).status_code == 403  # managers only
    a = (await mgr_api.get("/api/analytics", params={"days": 7})).json()
    today = a["daily"][-1]
    assert today["saved"] == 1 and today["blocked"] == 1
    assert a["channel"]["voice"] == 2 and a["channel"]["screen"] == 1
    assert a["block_reasons"][0]["reason"] == "Duplicate shipment"
    assert a["top_products"][0]["name"].startswith("Glucose")
