"""Buying stock: receive goods at a rate, compare with what we paid last time,
keep each product's average cost (for profit), and track what we owe each
supplier. Bills can be photographed and attached."""

from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process
from rapidfuzz.utils import default_process
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Attachment, Inventory, LedgerEntry, Product, Purchase
from app.money import inr
from app.resolve import resolve_product
from app.rules.engine import payable
from app.tools.inventory import not_found_or_ambiguous
from app.tools.pending import draft, executor
from app.tools.registry import ToolContext, WriteArgs, tool


def _days_ago(at: datetime) -> str:
    days = (datetime.now(UTC) - at).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


def purchase_brief(p: Purchase) -> dict:
    return {"date": p.created_at.date().isoformat(), "when": _days_ago(p.created_at), "supplier": p.supplier,
            "quantity": p.quantity, "unit_cost": str(p.unit_cost), "bill_ref": p.bill_ref}


async def last_purchase(db: AsyncSession, product_id: int) -> Purchase | None:
    return await db.scalar(select(Purchase).where(Purchase.product_id == product_id)
                           .order_by(Purchase.created_at.desc(), Purchase.id.desc()).limit(1))


# ---------------------------------------------------------------- receive stock

class ReceiveStockIn(WriteArgs):
    product: str = Field(description="Product as spoken or its SKU, e.g. 'chawal', 'parle wala'.")
    quantity: int = Field(gt=0, description="Units received (bags, cartons, tins...).")
    unit_cost: float | None = Field(None, gt=0, description="Purchase rate per unit in rupees. If the employee did not "
                                                            "say it, leave it out and the tool will tell you to ask.")
    supplier: str | None = Field(None, description="Who supplied it.")
    bill_ref: str | None = Field(None, description="Bill / invoice number, if said.")
    attachment_id: int | None = Field(None, description="Id of an uploaded bill photo (set by the screen).")


@tool("receive_stock",
      "Draft goods received into stock at a purchase rate (maal aaya). Compares the rate with the last purchase. "
      "Read back; saved only after confirmation.",
      ReceiveStockIn, "medium")
async def receive_stock(ctx: ToolContext, db: AsyncSession, args: ReceiveStockIn) -> dict:
    res = await resolve_product(db, args.product)
    if not res.product:
        return not_found_or_ambiguous(args.product, res)
    p = res.product
    last = await last_purchase(db, p.id)

    if args.unit_cost is None:
        hint = (f" Last time it was {inr(last.unit_cost)} per {p.unit} from {last.supplier} ({_days_ago(last.created_at)})."
                if last else "")
        return {"ok": False, "status": "needs_clarification", "missing": "unit_cost",
                "question": f"Ask the purchase rate per {p.unit} for {p.name}.{hint} Offer the last rate if they want it.",
                "last_purchase": purchase_brief(last) if last else None}

    rate = Decimal(str(args.unit_cost)).quantize(Decimal("0.01"))
    total = rate * args.quantity
    change_pct = None
    compare = ""
    if last and last.unit_cost > 0:
        change_pct = float((rate - last.unit_cost) / last.unit_cost * 100)
        if abs(change_pct) < 0.5:
            compare = f" Same rate as last time ({_days_ago(last.created_at)})."
        else:
            word = "costlier" if change_pct > 0 else "cheaper"
            compare = (f" That is {abs(change_pct):.0f}% {word} than last time "
                       f"({inr(last.unit_cost)} from {last.supplier}, {_days_ago(last.created_at)}).")

    bill = ""
    if args.attachment_id:
        if not await db.get(Attachment, args.attachment_id):
            return {"ok": False, "status": "error", "error": "That bill photo was not found; upload it again."}
        bill = " Bill photo attached."
    summary = (f"Add {args.quantity} {p.unit} {p.name} to stock"
               + (f" from {args.supplier}" if args.supplier else "")
               + f" at {inr(rate)} per {p.unit}, total {inr(total)}."
               + (f" Bill no. {args.bill_ref}." if args.bill_ref else "") + bill + compare)
    result = await draft(ctx, db, kind="receive_stock", risk="medium", summary=summary, target=f"receive:{p.sku}",
                         payload={"product_id": p.id, "sku": p.sku, "name": p.name, "unit": p.unit,
                                  "quantity": args.quantity, "unit_cost": str(rate), "value": str(total),
                                  "supplier": args.supplier, "bill_ref": args.bill_ref,
                                  "attachment_id": args.attachment_id, "location": get_settings().default_location,
                                  "last_cost": str(last.unit_cost) if last else None, "change_pct": change_pct,
                                  "selling_price": str(p.unit_price),
                                  "_args": args.model_dump(exclude={"uncertain_fields"})})
    if result.get("ok"):
        result["price_check"] = {"last": purchase_brief(last) if last else None,
                                 "change_pct": round(change_pct, 1) if change_pct is not None else None}
    return result


@executor("receive_stock")
async def commit_receive_stock(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    product = await db.get(Product, p["product_id"], with_for_update=True)
    inv = await db.scalar(select(Inventory).where(Inventory.product_id == p["product_id"],
                                                  Inventory.location == p["location"]).with_for_update(of=Inventory))
    if inv is None:
        inv = Inventory(product_id=p["product_id"], location=p["location"], on_hand=0, reserved=0)
        db.add(inv)
    rate, qty = Decimal(p["unit_cost"]), p["quantity"]

    # Weighted average cost over everything on hand (all locations), before this receipt.
    held = max(0, await db.scalar(select(func.coalesce(func.sum(Inventory.on_hand), 0))
                                  .where(Inventory.product_id == p["product_id"])) or 0)
    old_avg = product.avg_cost or Decimal(0)
    prev_avg = str(old_avg)  # kept so an undo can restore it exactly
    if held > 0 and old_avg > 0:
        product.avg_cost = ((old_avg * held + rate * qty) / (held + qty)).quantize(Decimal("0.01"))
    else:
        product.avg_cost = rate
    inv.on_hand += qty

    purchase = Purchase(product_id=product.id, quantity=qty, unit_cost=rate, total_cost=Decimal(p["value"]),
                        supplier=p.get("supplier"), bill_ref=p.get("bill_ref"), attachment_id=p.get("attachment_id"),
                        location=p["location"], received_by=ctx.employee_id)
    db.add(purchase)
    entry = None
    if p.get("supplier"):
        # We now owe the supplier (credit on their account).
        entry = LedgerEntry(type="purchase", party=p["supplier"], amount=Decimal(p["value"]), direction="credit",
                            created_by=ctx.employee_id)
        db.add(entry)
    await db.flush()
    return {"ok": True, "status": "committed", "purchase_id": purchase.id, "sku": p["sku"], "on_hand": inv.on_hand,
            "ledger_entry_id": entry.id if entry else None, "prev_avg_cost": prev_avg,
            "avg_cost": str(product.avg_cost),
            "message": f"Added {qty} {p['unit']} {p['name']}. Now {inv.on_hand - inv.reserved} available; "
                       f"average cost {inr(product.avg_cost)} per {p['unit']}."}


# ---------------------------------------------------------------- last price

class LastPriceIn(BaseModel):
    product: str = Field(description="Product as spoken.")


@tool("get_last_price",
      "What we paid for a product recently (last purchases, average cost) and what we sell it for.",
      LastPriceIn, "low")
async def get_last_price(ctx: ToolContext, db: AsyncSession, args: LastPriceIn) -> dict:
    res = await resolve_product(db, args.product)
    if not res.product:
        return not_found_or_ambiguous(args.product, res)
    p = res.product
    recent = (await db.scalars(select(Purchase).where(Purchase.product_id == p.id)
                               .order_by(Purchase.created_at.desc()).limit(3))).all()
    margin = float((p.unit_price - p.avg_cost) / p.unit_price * 100) if p.unit_price and p.avg_cost else None
    return {"ok": True, "product": {"sku": p.sku, "name": p.name, "unit": p.unit},
            "recent_purchases": [purchase_brief(x) for x in recent], "avg_cost": str(p.avg_cost),
            "selling_price": str(p.unit_price), "margin_pct": round(margin, 1) if margin is not None else None}


# ---------------------------------------------------------------- paying suppliers

async def resolve_supplier(db: AsyncSession, spoken: str) -> tuple[str | None, list[str]]:
    names = sorted(set((await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type.in_(["purchase", "opening_payable"])))).all()))
    ranked = process.extract(spoken, names, scorer=fuzz.WRatio, processor=default_process, limit=3)
    if ranked and ranked[0][1] >= 85 and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 8):
        return ranked[0][0], []
    return None, [n for n, score, _ in ranked if score >= 55]


class PaySupplierIn(WriteArgs):
    supplier: str = Field(description="Supplier being paid, as spoken.")
    amount: float = Field(gt=0, description="Amount paid in rupees.")
    mode: str = Field("bank", description="cash, upi, cheque or bank.")
    reference: str | None = None


@tool("pay_supplier", "Draft a payment the business made to a supplier (managers only). Read back first.",
      PaySupplierIn, "high")
async def pay_supplier(ctx: ToolContext, db: AsyncSession, args: PaySupplierIn) -> dict:
    supplier, candidates = await resolve_supplier(db, args.supplier)
    if not supplier:
        if candidates:
            return {"ok": False, "status": "needs_clarification", "candidates": candidates,
                    "question": f"Which supplier is '{args.supplier}'? Offer these."}
        return {"ok": False, "status": "not_found", "error": f"No supplier called '{args.supplier}'."}
    amount = Decimal(str(args.amount)).quantize(Decimal("0.01"))
    owed = await payable(db, supplier)
    summary = f"Pay {inr(amount)} by {args.mode} to {supplier}. We owe them {inr(owed)} before this."
    return await draft(ctx, db, kind="pay_supplier", risk="high", summary=summary, target=f"supplier:{supplier}",
                       payload={"supplier": supplier, "amount": str(amount), "mode": args.mode,
                                "reference": args.reference, "_args": args.model_dump(exclude={"uncertain_fields"})})


@executor("pay_supplier")
async def commit_pay_supplier(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    entry = LedgerEntry(type="supplier_payment", party=p["supplier"], amount=Decimal(p["amount"]),
                        direction="debit", created_by=ctx.employee_id)
    db.add(entry)
    await db.flush()
    left = await payable(db, p["supplier"])
    return {"ok": True, "status": "committed", "ledger_entry_id": entry.id,
            "message": f"Paid {inr(Decimal(p['amount']))} to {p['supplier']}. We still owe {inr(left)}."}


class PayableIn(BaseModel):
    supplier: str = Field(description="Supplier name as spoken.")


@tool("get_payable", "How much the business owes a supplier.", PayableIn, "low")
async def get_payable(ctx: ToolContext, db: AsyncSession, args: PayableIn) -> dict:
    supplier, candidates = await resolve_supplier(db, args.supplier)
    if not supplier:
        return {"ok": False, "status": "needs_clarification" if candidates else "not_found",
                "candidates": candidates, "question": f"Which supplier is '{args.supplier}'?"}
    return {"ok": True, "supplier": supplier, "we_owe": str(await payable(db, supplier))}
