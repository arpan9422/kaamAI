"""New customer sales orders ("Sharma Traders ke liye 60 biscuit ka naya order").

Drafted like every write; the order number is only allocated when the order is
actually saved, so the assistant can never quote a number for an order that does
not exist. Orders from floor staff always go to the manager (rules.yaml)."""

from decimal import Decimal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process
from rapidfuzz.utils import default_process
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.config import get_settings
from app.models import Inventory, LedgerEntry, SalesOrder, SalesOrderLine
from app.money import inr
from app.resolve import resolve_product
from app.tools.inventory import not_found_or_ambiguous
from app.tools.pending import draft, executor
from app.tools.registry import ToolContext, WriteArgs, tool
from app.tools.shipment import UNIT_WORDS


async def resolve_customer(db: AsyncSession, spoken: str) -> tuple[str | None, list[str]]:
    """A known customer name for what was said ("sharma trader" -> "Sharma Traders")."""
    names = set((await db.scalars(select(SalesOrder.customer))).all())
    names |= set((await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type.in_(["sale", "payment", "opening_due"])))).all())
    ranked = process.extract(spoken, sorted(names), scorer=fuzz.WRatio, processor=default_process, limit=3)
    if ranked and ranked[0][1] >= 85 and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 8):
        return ranked[0][0], []
    return None, [n for n, score, _ in ranked if score >= 60]


class OrderItemIn(BaseModel):
    product: str = Field(description="Product name as spoken (e.g. 'glucose biscuit', 'chawal'). Never a unit like 'cartons'.")
    quantity: int = Field(gt=0, description="Number of units (cartons, bags, tins...).")


class CreateOrderIn(WriteArgs):
    customer: str = Field(description="Customer (shop / trader) name as spoken, e.g. 'Sharma Traders'.")
    items: list[OrderItemIn] = Field(min_length=1)
    destination: str | None = Field(None, description="City to deliver to. Defaults to where this customer's last order went.")
    new_customer: bool = Field(False, description="True only after the employee confirmed this is a brand-new customer "
                                                  "not in the list the tool offered.")


@tool("create_order",
      "Draft a NEW customer sales order (customer, products, quantities, destination). Nothing is saved and no "
      "order number exists until confirm_action; orders from floor staff then go to the manager for approval.",
      CreateOrderIn, "high")
async def create_order(ctx: ToolContext, db: AsyncSession, args: CreateOrderIn) -> dict:
    customer, candidates = await resolve_customer(db, args.customer)
    is_new = not customer
    if not customer:
        if candidates and not args.new_customer:
            return {"ok": False, "status": "needs_clarification", "candidates": candidates,
                    "question": f"Which customer is '{args.customer}'? Offer these, or ask if it is a new customer."}
        if not args.new_customer:
            return {"ok": False, "status": "needs_clarification",
                    "question": f"'{args.customer}' is not a customer we know. Ask if it is a new customer "
                                "and the exact name; then call again with new_customer true."}
        customer = args.customer.strip().title()

    destination = args.destination
    if not destination:
        last = await db.scalar(select(SalesOrder).where(SalesOrder.customer == customer)
                               .order_by(SalesOrder.id.desc()).limit(1))
        destination = last.destination if last else None
    if not destination:
        return {"ok": False, "status": "needs_clarification", "question": "Ask which city to deliver this order to."}

    loc = get_settings().default_location
    lines, value, short = [], Decimal(0), []
    for item in args.items:
        if item.product.strip().lower() in UNIT_WORDS:
            return {"ok": False, "status": "needs_clarification", "question": "Ask which product this quantity is for."}
        res = await resolve_product(db, item.product)
        if not res.product:
            return not_found_or_ambiguous(item.product, res)
        p = res.product
        if any(l["product_id"] == p.id for l in lines):
            return {"ok": False, "status": "needs_clarification",
                    "question": f"{p.name} was said twice. Ask for the total quantity."}
        inv = await db.scalar(select(Inventory).where(Inventory.product_id == p.id, Inventory.location == loc))
        available = (inv.on_hand - inv.reserved) if inv else 0
        if item.quantity > available:
            short.append(f"only {available} {p.unit} of {p.name} in stock now")
        value += p.unit_price * item.quantity
        lines.append({"product_id": p.id, "sku": p.sku, "name": p.name, "unit": p.unit, "quantity": item.quantity})

    what = ", ".join(f"{l['quantity']} {l['unit']} {l['name']}" for l in lines)
    summary = (f"New order for {customer}{' (new customer)' if is_new else ''}: "
               f"{what} to {destination}. Value {inr(value)}.")
    if short:
        summary += " Note: " + "; ".join(short) + "."
    result = await draft(ctx, db, kind="create_order", risk="high", summary=summary,
                         target=f"customer:{customer}", payload={
        "customer": customer, "destination": destination, "lines": lines, "value": str(value),
        "new_customer": is_new, "_args": args.model_dump(exclude={"uncertain_fields"}),
    })
    if result.get("status") == "needs_confirmation":
        result["instruction"] += " The order number is given only after it is saved; never make one up."
    return result


async def next_order_ref(db: AsyncSession) -> str:
    refs = (await db.scalars(select(SalesOrder.order_ref))).all()
    numbers = [int(r) for r in refs if r.isdigit()]
    return str(max(numbers, default=4500) + 1)


@executor("create_order")
async def commit_create_order(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    # Serialise numbering: two orders saved at once must not get the same number.
    await db.execute(select(func.pg_advisory_xact_lock(4521)))
    ref = await next_order_ref(db)
    order = SalesOrder(order_ref=ref, customer=p["customer"], destination=p["destination"], status="open")
    db.add(order)
    await db.flush()
    db.add_all(SalesOrderLine(order_id=order.id, product_id=l["product_id"], quantity=l["quantity"])
               for l in p["lines"])
    await db.flush()
    events.publish({"type": "order", "order_ref": ref, "customer": p["customer"]})
    what = ", ".join(f"{l['quantity']} {l['unit']} {l['name']}" for l in p["lines"])
    return {"ok": True, "status": "committed", "order_ref": ref, "customer": p["customer"], "destination": p["destination"],
            "message": f"Order {ref} saved for {p['customer']}: {what} to {p['destination']}."}
