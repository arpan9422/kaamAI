"""Paper register import: rows are matched, checked by a person, then saved in one go."""

import pytest
from sqlalchemy import select

from app import importer
from app.db import SessionLocal
from app.models import Inventory, Product
from app.rules.engine import outstanding, payable
from tests.conftest import as_user

JPEG = ("page1.jpg", b"\xff\xd8\xff\xe0page", "image/jpeg")


@pytest.fixture
def register(monkeypatch):
    read = {"rows": []}

    async def fake(images, kind):
        return read

    monkeypatch.setattr(importer, "read_register", fake)
    return read


async def scan(client, kind: str):
    return await client.post("/api/import/scan", data={"kind": kind}, files=[("files", JPEG)])


async def test_stock_rows_are_matched_and_new_items_proposed(register):
    register["rows"] = [
        {"name": "चावल", "name_en": "Rice", "quantity": 42, "unit": "bori", "photo": 1},
        {"name": "ग्लूकोज बिस्किट", "name_en": "Glucose Biscuits", "quantity": 75, "photo": 1, "unsure": True},
        {"name": "मोदक पीठ", "name_en": "Modak Flour", "quantity": 12, "unit": "bag", "rate": 900,
         "aliases_hi": ["मोदक आटा"], "aliases_mr": ["मोदक पीठ"], "photo": 1},
    ]
    async with as_user(3) as owner:
        r = (await scan(owner, "stock")).json()
    rows = {row["read"]: row for row in r["rows"]}
    assert rows["ग्लूकोज बिस्किट"]["match"]["sku"] == "BISC-GLU" and rows["ग्लूकोज बिस्किट"]["unsure"]
    new = rows["मोदक पीठ"]
    assert new["match"] is None and new["name"] == "Modak Flour" and "मोदक आटा" in new["aliases"]
    assert new["photo_url"] == r["photos"][0]


async def test_saving_sets_stock_and_creates_products(register):
    async with as_user(3) as owner:
        r = (await scan(owner, "stock")).json()
        async with SessionLocal() as db:
            biscuit = await db.scalar(select(Product).where(Product.sku == "BISC-GLU"))
        saved = (await owner.post("/api/import/commit", json={
            "kind": "stock", "attachment_ids": r["attachment_ids"],
            "stock": [{"sku": biscuit.sku, "name": biscuit.name, "quantity": 75},
                      {"name": "Modak Flour", "unit": "bag", "quantity": 12, "rate": 900, "aliases": ["मोदक पीठ"]}],
        })).json()
    assert saved == {"ok": True, "kind": "stock", "products_created": 1, "products_updated": 1, "balances": 0}
    async with SessionLocal() as db:
        modak = await db.scalar(select(Product).where(Product.name == "Modak Flour"))
        inv = await db.scalar(select(Inventory).where(Inventory.product_id == modak.id))
        b = await db.scalar(select(Inventory).where(Inventory.product_id == biscuit.id))
    assert inv.on_hand == 12 and modak.avg_cost == 900 and "मोदक पीठ" in modak.aliases
    assert b.on_hand == max(75, b.reserved)


async def test_khata_adds_opening_balances(register):
    register["rows"] = [{"name": "शर्मा ट्रेडर्स", "name_en": "Sharma Traders", "amount": 12500, "side": "owes_us"},
                        {"name": "श्री ट्रेडर्स", "name_en": "Shree Traders", "amount": 8000, "side": "we_owe"}]
    async with SessionLocal() as db:
        due0, owe0 = await outstanding(db, "Sharma Traders"), await payable(db, "Shree Traders")
    async with as_user(3) as owner:
        r = (await scan(owner, "khata")).json()
        assert [row["party"] for row in r["rows"]] == ["Sharma Traders", "Shree Traders"]
        await owner.post("/api/import/commit", json={
            "kind": "khata", "attachment_ids": r["attachment_ids"],
            "khata": [{"party": row["party"], "amount": row["amount"], "side": row["side"]} for row in r["rows"]]})
    async with SessionLocal() as db:
        assert await outstanding(db, "Sharma Traders") - due0 == 12500
        assert await payable(db, "Shree Traders") - owe0 == 8000


async def test_floor_workers_cannot_import(register, api):
    assert (await scan(api, "stock")).status_code == 403
    assert (await api.post("/api/import/commit", json={"kind": "khata", "khata": []})).status_code == 403


async def test_photos_from_another_store_are_refused(register):
    async with as_user(3) as owner:
        r = (await scan(owner, "stock")).json()
    async with as_user(5, 2) as other:  # Meera, manager of the Nashik store
        bad = await other.post("/api/import/commit", json={"kind": "stock", "attachment_ids": r["attachment_ids"],
                                                           "stock": []})
    assert bad.status_code == 400


async def test_pages_are_read_in_parallel_and_a_bad_page_is_named(monkeypatch):
    import asyncio

    from app import bills

    running, peak = [0], [0]
    pages = {b"p1": [{"name": "Rice", "quantity": 10}], b"p3": [{"name": "Sugar", "quantity": 5}]}

    async def fake(images, kind):
        (data, _), = images
        running[0] += 1
        peak[0] = max(peak[0], running[0])
        await asyncio.sleep(0.05)
        running[0] -= 1
        if data.endswith(b"p2"):
            raise bills.BillError("blurry")
        return {"rows": pages[data[-2:]]}

    monkeypatch.setattr(importer, "read_register", fake)
    files = [("files", (f"p{i}.jpg", b"\xff\xd8\xff\xe0p" + str(i).encode(), "image/jpeg")) for i in (1, 2, 3)]
    async with as_user(3) as owner:
        r = (await owner.post("/api/import/scan", data={"kind": "stock"}, files=files)).json()
    assert peak[0] == 3  # all three pages at once
    assert [(row["read"], row["photo_url"]) for row in r["rows"]] == [("Rice", r["photos"][0]), ("Sugar", r["photos"][2])]
    assert r["problems"] == ["Page 2 could not be read. Take a clearer photo of it and add it again."]


async def test_every_page_failing_is_an_error(monkeypatch):
    from app import bills

    async def fake(images, kind):
        raise bills.BillError("Reading the register is busy right now.")

    monkeypatch.setattr(importer, "read_register", fake)
    files = [("files", (f"p{i}.jpg", b"\xff\xd8\xff\xe0p" + str(i).encode(), "image/jpeg")) for i in (1, 2)]
    async with as_user(3) as owner:
        r = await owner.post("/api/import/scan", data={"kind": "stock"}, files=files)
    assert r.status_code == 400 and "busy" in r.json()["detail"]
