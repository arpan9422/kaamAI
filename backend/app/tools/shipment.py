"""Shipments and deliveries. Lookups run directly; writes are drafted and
committed by confirm_action (see pending.py)."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from app.money import inr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Delivery, Inventory, LedgerEntry, Product, SalesOrder, Shipment, ShipmentItem
from app.resolve import resolve_from, resolve_product
from app.tools.inventory import not_found_or_ambiguous, product_brief
from app.tools.pending import draft, executor
from app.tools.registry import ToolContext, WriteArgs, tool


def shipment_brief(s: Shipment) -> dict:
    return {"shipment_id": s.id, "order_ref": s.order_ref, "destination": s.destination,
            "status": s.status,
            "items": [{**product_brief(i.product), "quantity": i.quantity} for i in s.items]}


async def _shipment_or_last(ctx: ToolContext, db: AsyncSession, shipment_id: int | None) -> Shipment | None:
    sid = shipment_id or await ctx.state.get_int("last_shipment_id")
    return await db.get(Shipment, sid) if sid else None


# ---------------------------------------------------------------- lookups

class GetShipmentIn(BaseModel):
    shipment_id: int | None = Field(None, description="Shipment number. Omit to use the latest shipment in this conversation.")
    order_ref: str | None = Field(None, description="Find the latest shipment for this order number instead.")


@tool("get_shipment", "Look up a shipment's status and items, by shipment number or order number.",
      GetShipmentIn, "low")
async def get_shipment(ctx: ToolContext, db: AsyncSession, args: GetShipmentIn) -> dict:
    if args.order_ref and not args.shipment_id:
        s = await db.scalar(select(Shipment).where(Shipment.order_ref == args.order_ref.strip())
                            .order_by(Shipment.id.desc()).limit(1))
    else:
        s = await _shipment_or_last(ctx, db, args.shipment_id)
    if not s:
        return {"ok": False, "status": "not_found", "error": "No matching shipment."}
    return {"ok": True, **shipment_brief(s)}


# ---------------------------------------------------------------- create shipment

# Said instead of a product name ("40 cartons"): not a product.
UNIT_WORDS = {"carton", "cartons", "bag", "bags", "tin", "tins", "box", "boxes", "peti", "bori", "bora",
              "packet", "packets", "piece", "pieces", "maal", "item", "items", "कार्टन", "बोरी", "पेटी"}


class ItemIn(BaseModel):
    product: str | None = Field(None, description="Product name as spoken (e.g. 'biscuit', 'chawal'). Omit it when the "
                                                  "order has a single product. Never put a unit like 'cartons' here.")
    quantity: int = Field(gt=0, description="Number of units (cartons, bags, tins...).")


class CreateShipmentIn(WriteArgs):
    order_ref: str | None = Field(None, description="Customer order number, e.g. '4521'.")
    destination: str | None = Field(None, description="City or address. Defaults to the order's destination.")
    items: list[ItemIn] = Field(min_length=1)
    dispatch_now: bool = Field(True, description="True when the employee says dispatch/bhejo; False to only pack and reserve stock.")


@tool("create_shipment",
      "Draft a shipment for an order (checks stock). Returns a read-back; nothing is saved until confirm_action.",
      CreateShipmentIn, "medium")
async def create_shipment(ctx: ToolContext, db: AsyncSession, args: CreateShipmentIn) -> dict:
    loc = get_settings().default_location
    order = None
    if args.order_ref:
        order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == args.order_ref.strip()))
        if not order:
            return {"ok": False, "status": "not_found", "error": f"Order {args.order_ref} not found."}
    destination = args.destination or (order.destination if order else None)
    if not destination:
        return {"ok": False, "status": "needs_clarification", "question": "Ask where to send it."}

    lines, value = [], Decimal(0)
    for item in args.items:
        spoken = item.product if item.product and item.product.strip().lower() not in UNIT_WORDS else None
        product = None
        if spoken and order:
            # Prefer what is on the order: "biscuit" for order 4521 means its biscuit line.
            on_order = resolve_from([l.product for l in order.lines], spoken)
            product = on_order.product
        if spoken and not product:
            res = await resolve_product(db, spoken)
            if not res.product:
                return not_found_or_ambiguous(spoken, res)
            product = res.product
        if not product and order and len(order.lines) == 1:
            product = order.lines[0].product
        elif not product:
            return {"ok": False, "status": "needs_clarification",
                    "question": "Ask which product this quantity is for.",
                    "order_lines": [product_brief(l.product) for l in order.lines] if order else []}

        inv = await db.scalar(select(Inventory).where(Inventory.product_id == product.id,
                                                      Inventory.location == loc))
        available = (inv.on_hand - inv.reserved) if inv else 0
        if item.quantity > available:
            return {"ok": False, "status": "blocked", "reason": "insufficient_stock",
                    "error": f"Only {available} {product.unit} of {product.name} available, "
                             f"{item.quantity} requested.",
                    "product": product_brief(product), "available": available}
        value += product.unit_price * item.quantity
        lines.append({"product_id": product.id, "sku": product.sku, "name": product.name,
                      "unit": product.unit, "quantity": item.quantity})

    what = ", ".join(f"{l['quantity']} {l['unit']} {l['name']}" for l in lines)
    verb = "Dispatch" if args.dispatch_now else "Pack (reserve stock for)"
    summary = (f"{verb} {what}"
               + (f" for order {order.order_ref} ({order.customer})" if order else "")
               + f" to {destination}. Value {inr(value)}.")
    return await draft(ctx, db, kind="create_shipment", risk="medium", summary=summary,
                       target=f"order:{order.order_ref}" if order else f"dest:{destination}", payload={
        "order_ref": order.order_ref if order else None, "customer": order.customer if order else None,
        "destination": destination, "dispatch_now": args.dispatch_now, "location": loc,
        "lines": lines, "value": str(value), "_args": args.model_dump(exclude={"uncertain_fields"}),
    })


async def _lock_inventory(db: AsyncSession, product_id: int, location: str) -> Inventory:
    inv = await db.scalar(select(Inventory).where(Inventory.product_id == product_id,
                                                  Inventory.location == location).with_for_update(of=Inventory))
    if inv is None:
        raise ValueError(f"No inventory record for product {product_id} at {location}")
    return inv


@executor("create_shipment")
async def commit_create_shipment(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    s = Shipment(order_ref=p["order_ref"], destination=p["destination"], created_by=ctx.employee_id,
                 status="dispatched" if p["dispatch_now"] else "created",
                 dispatched_at=datetime.now(UTC) if p["dispatch_now"] else None)
    for line in p["lines"]:
        inv = await _lock_inventory(db, line["product_id"], p["location"])
        available = inv.on_hand - inv.reserved
        if line["quantity"] > available:  # stock moved since the draft
            return {"ok": False, "status": "blocked", "reason": "insufficient_stock",
                    "error": f"Stock changed: only {available} {line['unit']} of {line['name']} left."}
        if p["dispatch_now"]:
            inv.on_hand -= line["quantity"]
        else:
            inv.reserved += line["quantity"]
        product = await db.get(Product, line["product_id"])
        # Freeze the selling price and our average cost now, for profit & loss.
        s.items.append(ShipmentItem(product_id=line["product_id"], quantity=line["quantity"],
                                    location=p["location"], unit_price=product.unit_price,
                                    unit_cost=product.avg_cost))
    db.add(s)
    await db.flush()
    if s.status == "dispatched":
        await _charge_customer(ctx, db, s)
    await ctx.state.set(last_shipment_id=s.id)
    await _refresh_order_status(db, p["order_ref"])
    return {"ok": True, "status": "committed", "shipment_id": s.id, "shipment_status": s.status,
            "message": f"Shipment {s.id} {'dispatched to' if s.status == 'dispatched' else 'packed for'} {s.destination}."}


async def _charge_customer(ctx: ToolContext, db: AsyncSession, s: Shipment) -> None:
    """On dispatch the customer owes the goods' value (sale = debit on their account)."""
    if not s.order_ref:
        return
    order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == s.order_ref))
    if not order:
        return
    value = sum((i.unit_price or Decimal(0)) * i.quantity for i in s.items)
    db.add(LedgerEntry(type="sale", party=order.customer, amount=value, direction="debit",
                       shipment_id=s.id, created_by=ctx.employee_id))


async def _refresh_order_status(db: AsyncSession, order_ref: str | None) -> None:
    if not order_ref:
        return
    order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == order_ref))
    if not order:
        return
    shipped: dict[int, int] = {}
    rows = await db.execute(
        select(ShipmentItem.product_id, ShipmentItem.quantity).join(Shipment)
        .where(Shipment.order_ref == order_ref, Shipment.status != "cancelled"))
    for pid, qty in rows:
        shipped[pid] = shipped.get(pid, 0) + qty
    done = all(shipped.get(l.product_id, 0) >= l.quantity for l in order.lines)
    order.status = "fulfilled" if done else ("partial" if shipped else "open")


# ---------------------------------------------------------------- dispatch status

class UpdateDispatchIn(WriteArgs):
    shipment_id: int | None = Field(None, description="Shipment number. Omit for the latest shipment in this conversation.")
    status: Literal["dispatched", "cancelled"]


@tool("update_dispatch_status",
      "Draft a status change for a shipment: dispatch a packed shipment, or cancel one not yet dispatched.",
      UpdateDispatchIn, "medium")
async def update_dispatch_status(ctx: ToolContext, db: AsyncSession, args: UpdateDispatchIn) -> dict:
    s = await _shipment_or_last(ctx, db, args.shipment_id)
    if not s:
        return {"ok": False, "status": "not_found", "error": "No matching shipment."}
    if s.status != "created":
        return {"ok": False, "status": "blocked", "reason": "invalid_status",
                "error": f"Shipment {s.id} is already {s.status}; only packed shipments can be "
                         f"dispatched or cancelled."}
    verb = "Dispatch" if args.status == "dispatched" else "Cancel"
    return await draft(ctx, db, kind="update_dispatch_status", risk="medium", target=f"shipment:{s.id}",
                       summary=f"{verb} shipment {s.id} to {s.destination}.",
                       payload={"shipment_id": s.id, "status": args.status})


@executor("update_dispatch_status")
async def commit_update_dispatch(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    s = await db.get(Shipment, p["shipment_id"], with_for_update=True)
    if s.status != "created":
        return {"ok": False, "status": "blocked", "error": f"Shipment {s.id} is now {s.status}."}
    for item in s.items:
        inv = await _lock_inventory(db, item.product_id, item.location)
        inv.reserved -= item.quantity
        if p["status"] == "dispatched":
            inv.on_hand -= item.quantity
    s.status = p["status"]
    if p["status"] == "dispatched":
        s.dispatched_at = datetime.now(UTC)
        await _charge_customer(ctx, db, s)
    await ctx.state.set(last_shipment_id=s.id)
    await _refresh_order_status(db, s.order_ref)
    return {"ok": True, "status": "committed", "shipment_id": s.id, "shipment_status": s.status}


# ---------------------------------------------------------------- delivery

class RecordDeliveryIn(WriteArgs):
    shipment_id: int | None = Field(None, description="Shipment number. Omit for the latest shipment in this conversation.")
    outcome: Literal["delivered", "failed", "partial"]
    remarks: str | None = Field(None, description="Anything the employee said, e.g. who received it or why it failed.")


@tool("record_delivery", "Draft a delivery confirmation (delivered, failed or partial) for a dispatched shipment.",
      RecordDeliveryIn, "medium")
async def record_delivery(ctx: ToolContext, db: AsyncSession, args: RecordDeliveryIn) -> dict:
    s = await _shipment_or_last(ctx, db, args.shipment_id)
    if not s:
        return {"ok": False, "status": "not_found", "error": "No matching shipment."}
    if s.status != "dispatched":
        return {"ok": False, "status": "blocked", "reason": "invalid_status",
                "error": f"Shipment {s.id} is {s.status}; only dispatched shipments can be marked delivered."}
    summary = f"Mark shipment {s.id} to {s.destination} as {args.outcome}" + (
        f" ({args.remarks})" if args.remarks else "") + "."
    return await draft(ctx, db, kind="record_delivery", risk="medium", summary=summary, target=f"shipment:{s.id}",
                       payload={"shipment_id": s.id, "outcome": args.outcome, "remarks": args.remarks})


@executor("record_delivery")
async def commit_record_delivery(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    s = await db.get(Shipment, p["shipment_id"], with_for_update=True)
    if s.status != "dispatched":
        return {"ok": False, "status": "blocked", "error": f"Shipment {s.id} is now {s.status}."}
    db.add(Delivery(shipment_id=s.id, outcome=p["outcome"], remarks=p["remarks"],
                    recorded_by=ctx.employee_id))
    s.status = "delivered" if p["outcome"] in ("delivered", "partial") else "failed"
    await ctx.state.set(last_shipment_id=s.id)
    return {"ok": True, "status": "committed", "shipment_id": s.id, "shipment_status": s.status}


