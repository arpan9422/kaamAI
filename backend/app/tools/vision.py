"""Camera check: while the worker's camera is on, Gemini Live sees the goods, and these
tools take the latest frame for a careful count or a damage note.

They never change stock or money. The photo is kept as evidence (an Attachment), the
count is compared with what the order, shipment or read-back says, and any change is
left to the usual draft -> read-back -> confirm flow."""

import time

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import bills, credits, llm
from app.models import Attachment, Product, SalesOrder, Shipment
from app.resolve import resolve_from
from app.tenancy import store_or_none
from app.tools.registry import ToolContext, tool

FRAME_MAX_AGE = 15  # seconds: an older frame isn't what the worker is pointing at now
COUNT_TIMEOUT = 10  # seconds a model gets for one count before its turn passes on
SECOND_LOOK_WAIT = 4  # seconds to wait for the cross-check once the first count is back

COUNT_PROMPT = """This is a photo from a phone camera in an Indian warehouse or shop.
Count the {what} you can see. Count only whole units you can actually see (cartons, bags,
tins, boxes...), including ones partly hidden behind others if you can see their edge.
Do not guess units you cannot see at all. Say how sure you are: high if every unit is
clearly visible, medium if some are partly hidden, low if the photo is blurry, dark or
cut off. In `counted`, say in a few words what you counted (e.g. "brown cartons marked
Parle-G"). In `note`, mention anything that would make the count wrong (stack goes out
of frame, damaged units, mixed products)."""

COUNT_SCHEMA = {
    "type": "object",
    "properties": {
        "count": {"type": "integer"},
        "counted": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "note": {"type": "string"},
    },
    "required": ["count", "confidence"],
}

DAMAGE_PROMPT = """This is a photo from a phone camera of goods in an Indian warehouse or at a
delivery. Look for damage: torn or crushed cartons, wet or stained packaging, leaking tins
or oil, burst bags, broken seals. Describe what you see in one or two short plain
sentences, and how many units look damaged. If nothing looks damaged, say so."""

DAMAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "damaged": {"type": "boolean"},
        "damaged_units": {"type": "integer"},
        "description": {"type": "string"},
    },
    "required": ["damaged", "description"],
}


async def read_frame(data: bytes, prompt: str, schema: dict) -> dict:
    """Tests replace this with a fake."""
    from google.genai import types

    try:
        answer = await llm.generate("camera", [types.Part.from_bytes(data=data, mime_type="image/jpeg"), prompt],
                                    schema=schema, timeout=COUNT_TIMEOUT, thinking="low")
    except llm.LLMUnavailable as e:
        raise bills.BillError("The camera reader is busy right now; try again in a moment.") from e
    return bills.parse_json(answer.text)


async def count_frame(data: bytes, prompt: str, schema: dict) -> list[dict]:
    """Two different vision models count the same frame at once, so a miscount by one is
    caught instead of trusted. Each answer carries its `model`. Tests replace this."""
    from google.genai import types

    # The worker is holding the phone up waiting: think briefly, give up on a slow model,
    # and wait only a few seconds for the second look once the first is back.
    answers = await llm.generate_many("camera", [types.Part.from_bytes(data=data, mime_type="image/jpeg"), prompt],
                                      n=2, schema=schema, timeout=COUNT_TIMEOUT, deadline=COUNT_TIMEOUT + 2,
                                      grace=SECOND_LOOK_WAIT, thinking="low")
    if not answers:
        raise bills.BillError("The camera reader is busy right now; count by hand this time.")
    return [{**bills.parse_json(a.text), "model": a.model} for a in answers]


async def _no_credits() -> dict | None:
    try:
        await credits.ensure(store_or_none())
    except credits.CreditsPaused as e:
        return {"ok": False, "error": str(e),
                "instruction": "Say the store's AI credits are used up, so the camera can't look now: count by hand, "
                               "and ask the owner to recharge. Nothing was changed."}
    return None


def agree(a: int, b: int) -> bool:
    """Within one unit, or 5% of a big stack."""
    return abs(a - b) <= max(1, round(0.05 * max(a, b)))


def set_frame(ctx: ToolContext, jpeg: bytes) -> None:
    ctx.extra["frame"] = (jpeg, time.monotonic())


def latest_frame(ctx: ToolContext) -> bytes | None:
    frame = ctx.extra.get("frame")
    if not frame or time.monotonic() - frame[1] > FRAME_MAX_AGE:
        return None
    return frame[0]


NO_CAMERA = {"ok": False, "status": "no_camera",
             "error": "The camera is off, so there is nothing to look at.",
             "instruction": "Ask the employee to tap the camera button and point the phone at the goods, "
                            "then try again. Do not guess a count."}


def _save(db: AsyncSession, ctx: ToolContext, jpeg: bytes, kind: str, extracted: dict) -> Attachment:
    a = Attachment(kind=kind, path=bills.store_file(jpeg, "image/jpeg"), mime="image/jpeg", size=len(jpeg),
                   uploaded_by=ctx.employee_id, extracted=extracted)
    db.add(a)
    return a


async def _expected(db: AsyncSession, ctx: ToolContext, what: str, order_ref: str | None,
                    shipment_id: int | None) -> tuple[int | None, str | None]:
    """How many the paperwork says, for the product named in `what` (or everything)."""
    lines: list[tuple[Product, int]] = []
    source = None
    if shipment_id:
        s = await db.get(Shipment, shipment_id)
        if s:
            lines, source = [(i.product, i.quantity) for i in s.items], f"shipment {s.id}"
    elif order_ref:
        o = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == order_ref.strip()))
        if o:
            lines, source = [(ln.product, ln.quantity) for ln in o.lines], f"order {o.order_ref}"
    if not lines:
        return None, None
    if len(lines) > 1:
        hit = resolve_from([p for p, _ in lines], what)
        if hit.product:
            lines = [(p, q) for p, q in lines if p.id == hit.product.id]
    return sum(q for _, q in lines), source


class LookAndCountIn(BaseModel):
    what: str = Field(description="What to count, as the employee said it (e.g. 'biscuit cartons', 'chawal ki bori').")
    expected: int | None = Field(None, description="The number to check against, if the employee or the draft "
                                                   "you just read back says one (e.g. 45 from the challan).")
    order_ref: str | None = Field(None, description="Order number whose quantity to check against.")
    shipment_id: int | None = Field(None, description="Shipment number whose quantity to check against.")


@tool("look_and_count",
      "Count goods through the employee's camera (when it is on), e.g. 'dekh ke gino', 'camera se count karo', "
      "and compare with the order, shipment or draft. Keeps the photo as proof. Changes nothing.",
      LookAndCountIn, "low")
async def look_and_count(ctx: ToolContext, db: AsyncSession, args: LookAndCountIn) -> dict:
    jpeg = latest_frame(ctx)
    if jpeg is None:
        return NO_CAMERA
    if (paused := await _no_credits()) is not None:
        return paused
    readings = await count_frame(jpeg, COUNT_PROMPT.format(what=args.what), COUNT_SCHEMA)
    await credits.spend(store_or_none(), "camera_count", employee_id=ctx.employee_id)
    seen = readings[0]
    count = int(seen.get("count") or 0)
    counts = [{"model": r.get("model"), "count": int(r.get("count") or 0)} for r in readings]
    sure = all(agree(count, c["count"]) for c in counts)
    expected, source = args.expected, "the draft" if args.expected is not None else None
    if expected is None:
        expected, source = await _expected(db, ctx, args.what, args.order_ref, args.shipment_id)
    a = _save(db, ctx, jpeg, "camera_count", {
        "what": args.what, "count": count, "expected": expected, "source": source,
        "counted": seen.get("counted"), "confidence": seen.get("confidence"), "note": seen.get("note"),
        "order_ref": args.order_ref, "shipment_id": args.shipment_id, "counts": counts, "sure": sure})
    await db.flush()

    result = {"ok": True, "count": count, "counted": seen.get("counted"), "confidence": seen.get("confidence"),
              "note": seen.get("note"), "counts": counts, "sure": sure,
              "photo_id": a.id, "photo_url": f"/api/uploads/{a.id}"}
    if not sure:
        numbers = " and ".join(str(c["count"]) for c in counts)
        result["instruction"] = (f"Two careful looks at the photo gave different counts ({numbers}), so the count "
                                 "is not sure. Say both numbers, and ask the employee to step back so every unit is "
                                 "in view, or to count by hand. Do not change any quantity from this. Nothing was changed.")
        return result
    if expected is None:
        result["instruction"] = "Tell the employee the count. Nothing was changed."
    else:
        result.update(expected=expected, against=source, matches=count == expected, difference=count - expected)
        result["instruction"] = (
            f"Say: the camera sees {count}, {source} says {expected}. "
            + ("They match." if count == expected else
               "They don't match. Ask whether to recount or change the quantity; change a draft only if "
               "they say so (amend_pending_action), and still read it back.")
            + " Nothing was changed.")
    if seen.get("confidence") == "low":
        result["instruction"] += " The photo was unclear: suggest holding the phone steady with all the goods in view."
    return result


class ReportDamageIn(BaseModel):
    shipment_id: int | None = Field(None, description="Shipment the goods belong to. Omit for the latest in this conversation.")
    note: str | None = Field(None, description="What the employee said about the damage.")


@tool("report_damage",
      "Look at damaged goods through the camera and keep the photo with a short description, as proof for a "
      "partial or failed delivery or a supplier claim. Changes nothing by itself.",
      ReportDamageIn, "low")
async def report_damage(ctx: ToolContext, db: AsyncSession, args: ReportDamageIn) -> dict:
    jpeg = latest_frame(ctx)
    if jpeg is None:
        return NO_CAMERA
    if (paused := await _no_credits()) is not None:
        return paused
    seen = await read_frame(jpeg, DAMAGE_PROMPT, DAMAGE_SCHEMA)
    await credits.spend(store_or_none(), "damage_photo", employee_id=ctx.employee_id)
    sid = args.shipment_id or await ctx.state.get_int("last_shipment_id")
    if sid and not await db.get(Shipment, sid):
        sid = None
    a = _save(db, ctx, jpeg, "damage", {"shipment_id": sid, "note": args.note, **seen})
    await db.flush()
    result = {"ok": True, "damaged": bool(seen.get("damaged")), "damaged_units": seen.get("damaged_units"),
              "description": seen.get("description"), "shipment_id": sid, "photo_id": a.id,
              "photo_url": f"/api/uploads/{a.id}"}
    result["instruction"] = (
        "Tell the employee what you see in one sentence. The photo is saved. "
        + ("If they are recording a delivery, offer record_delivery as partial or failed with this description "
           "in remarks; draft it only if they say so." if seen.get("damaged") else "")
    )
    return result
