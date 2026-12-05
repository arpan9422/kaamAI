"""Camera check: counts come from the photo, are compared with the paperwork, and change nothing."""

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Attachment, Inventory, PendingAction
from app.tools import execute
from app.tools import vision

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


@pytest.fixture
def camera(monkeypatch):
    """A camera that sees `seen`; returns the prompts it was asked."""
    asked: list[str] = []
    seen = {"count": 43, "counted": "brown cartons", "confidence": "high"}

    async def fake(data, prompt, schema):
        asked.append(prompt)
        return [dict(seen, model="model-a"), dict(seen, model="model-b")]

    monkeypatch.setattr(vision, "count_frame", fake)
    return seen, asked


async def stock_total() -> int:
    async with SessionLocal() as db:
        return int(await db.scalar(select(func.sum(Inventory.on_hand + Inventory.reserved))))


async def test_camera_off_means_no_guess(ctx, camera):
    r = await execute(ctx, "look_and_count", {"what": "cartons"})
    assert r["status"] == "no_camera" and not camera[1]


async def test_count_against_order_says_both_numbers(ctx, camera):
    vision.set_frame(ctx, JPEG)
    before = await stock_total()
    r = await execute(ctx, "look_and_count", {"what": "biscuit cartons", "order_ref": "4521"})
    assert r["ok"] and r["count"] == 43 and r["expected"] == 60 and r["matches"] is False
    assert r["difference"] == -17 and "order 4521" in r["instruction"]
    assert "biscuit cartons" in camera[1][0]
    # Nothing changed: no stock moved, no draft made; the photo is kept as proof.
    assert await stock_total() == before
    async with SessionLocal() as db:
        assert not (await db.scalars(select(PendingAction).where(PendingAction.session_id == ctx.session_id))).all()
        a = await db.get(Attachment, r["photo_id"])
    assert a.kind == "camera_count" and a.extracted["count"] == 43 and a.extracted["expected"] == 60


async def test_count_against_the_draft_number(ctx, camera):
    camera[0]["count"] = 45
    vision.set_frame(ctx, JPEG)
    r = await execute(ctx, "look_and_count", {"what": "cartons", "expected": 45})
    assert r["matches"] is True and r["against"] == "the draft"


async def test_old_frame_is_not_used(ctx, camera):
    vision.set_frame(ctx, JPEG)
    jpeg, at = ctx.extra["frame"]
    ctx.extra["frame"] = (jpeg, at - vision.FRAME_MAX_AGE - 1)
    assert (await execute(ctx, "look_and_count", {"what": "cartons"}))["status"] == "no_camera"


async def test_damage_photo_is_kept_with_the_shipment(ctx, monkeypatch):
    async def fake(data, prompt, schema):
        return {"damaged": True, "damaged_units": 2, "description": "Two cartons crushed and wet."}

    monkeypatch.setattr(vision, "read_frame", fake)
    vision.set_frame(ctx, JPEG)
    await ctx.state.set(last_shipment_id=1)
    r = await execute(ctx, "report_damage", {"note": "do carton geele hain"})
    assert r["damaged"] and r["damaged_units"] == 2 and "record_delivery" in r["instruction"]
    async with SessionLocal() as db:
        a = await db.get(Attachment, r["photo_id"])
    assert a.kind == "damage" and a.extracted["note"] == "do carton geele hain"


async def test_two_models_that_disagree_make_the_count_unsure(ctx, monkeypatch):
    async def fake(data, prompt, schema):
        return [{"count": 43, "confidence": "high", "model": "model-a"},
                {"count": 38, "confidence": "medium", "model": "model-b"}]

    monkeypatch.setattr(vision, "count_frame", fake)
    vision.set_frame(ctx, JPEG)
    r = await execute(ctx, "look_and_count", {"what": "cartons", "order_ref": "4521"})
    assert r["sure"] is False and "matches" not in r
    assert "43 and 38" in r["instruction"] and "count by hand" in r["instruction"]
    async with SessionLocal() as db:
        a = await db.get(Attachment, r["photo_id"])
    assert a.extracted["counts"] == [{"model": "model-a", "count": 43}, {"model": "model-b", "count": 38}]


def test_close_counts_agree():
    assert vision.agree(43, 44) and vision.agree(100, 104) and not vision.agree(43, 38) and not vision.agree(10, 12)
