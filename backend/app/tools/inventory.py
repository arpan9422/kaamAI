"""Read-only lookups: stock and orders (risk: low, no confirmation)."""

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Inventory, SalesOrder
from app.resolve import resolve_product
from app.tools.registry import ToolContext, tool


def product_brief(p) -> dict:
    return {"sku": p.sku, "name": p.name, "unit": p.unit}


def not_found_or_ambiguous(spoken: str, res) -> dict:
    if res.ambiguous:
        return {"ok": False, "status": "needs_clarification",
                "question": f"'{spoken}' could be several products. Ask which one.",
                "candidates": [product_brief(p) for p in res.candidates]}
    return {"ok": False, "status": "not_found",
            "error": f"No product matches '{spoken}'. Ask the employee to name it differently."}


class CheckStockIn(BaseModel):
    product: str = Field(description="Product as the employee said it, e.g. 'chawal', 'parle wala', 'tel tin', or a SKU.")


@tool("check_stock", "Check how much of a product is in the warehouse (on hand, reserved, available).",
      CheckStockIn, "low")
async def check_stock(ctx: ToolContext, db: AsyncSession, args: CheckStockIn) -> dict:
    res = await resolve_product(db, args.product)
    if not res.product:
        return not_found_or_ambiguous(args.product, res)
    rows = (await db.scalars(select(Inventory).where(Inventory.product_id == res.product.id))).all()
    return {
        "ok": True,
        "product": product_brief(res.product),
        "locations": [{"location": r.location, "on_hand": r.on_hand, "reserved": r.reserved,
                       "available": r.on_hand - r.reserved} for r in rows],
        "available_total": sum(r.on_hand - r.reserved for r in rows),
    }


class GetOrderIn(BaseModel):
    order_ref: str = Field(description="Order number, e.g. '4521'.")


@tool("get_order", "Look up a customer sales order: customer, destination and ordered lines.",
      GetOrderIn, "low")
async def get_order(ctx: ToolContext, db: AsyncSession, args: GetOrderIn) -> dict:
    order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == args.order_ref.strip()))
    if not order:
        return {"ok": False, "status": "not_found", "error": f"Order {args.order_ref} not found."}
    return {"ok": True, "order_ref": order.order_ref, "customer": order.customer,
            "destination": order.destination, "status": order.status,
            "lines": [{**product_brief(l.product), "quantity": l.quantity} for l in order.lines]}
