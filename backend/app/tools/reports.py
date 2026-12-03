"""Quick read-only answers for managers: today at a glance, low stock, pending
approvals, and who owes whom. No confirmation needed; nothing changes."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApprovalTask, AuditEvent, Employee, Inventory, LedgerEntry, PendingAction, Shipment
from app.money import inr
from app.pnl import period_start, signed_total, stock_value
from app.rules.engine import outstanding, payable
from app.tools.registry import ToolContext, tool


class NoArgs(BaseModel):
    pass


@tool("get_today_summary",
      "Today at a glance: shipments out and their value, money collected, things stopped by rules, "
      "approvals waiting, low-stock items and stock value.",
      NoArgs, "low")
async def get_today_summary(ctx: ToolContext, db: AsyncSession, args: NoArgs) -> dict:
    start = period_start("today")
    out = (await db.execute(select(func.count(), func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
        LedgerEntry.type == "sale", LedgerEntry.shipment_id.is_not(None), LedgerEntry.direction == "debit",
        LedgerEntry.created_at >= start))).one()
    blocked = await db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.status == "blocked", AuditEvent.created_at >= start)) or 0
    waiting = await db.scalar(select(func.count()).select_from(ApprovalTask).where(ApprovalTask.status == "pending")) or 0
    low = await db.scalar(select(func.count()).select_from(Inventory).where(
        Inventory.on_hand - Inventory.reserved < 20)) or 0
    packed = await db.scalar(select(func.count()).select_from(Shipment).where(Shipment.status == "created")) or 0
    return {"ok": True, "shipments_dispatched": int(out[0]), "dispatched_value": inr(Decimal(out[1])),
            "collected": inr(await signed_total(db, "payment", start, positive="credit")),
            "stopped_by_rules": blocked, "approvals_waiting": waiting, "packed_not_dispatched": packed,
            "low_stock_items": low, "stock_value_at_cost": inr(await stock_value(db))}


class LowStockIn(BaseModel):
    below: int = Field(20, description="Show items with fewer than this many units available.")


@tool("get_low_stock", "Products running low (available below a level), lowest first.", LowStockIn, "low")
async def get_low_stock(ctx: ToolContext, db: AsyncSession, args: LowStockIn) -> dict:
    rows = (await db.scalars(select(Inventory).where(Inventory.on_hand - Inventory.reserved < args.below)
                             .order_by(Inventory.on_hand - Inventory.reserved))).all()
    return {"ok": True, "below": args.below,
            "items": [{"name": r.product.name, "unit": r.product.unit, "available": r.on_hand - r.reserved}
                      for r in rows]}


@tool("get_pending_approvals", "Requests waiting for a manager's approval, with who asked and why.", NoArgs, "low")
async def get_pending_approvals(ctx: ToolContext, db: AsyncSession, args: NoArgs) -> dict:
    rows = (await db.execute(
        select(ApprovalTask, PendingAction, Employee)
        .join(PendingAction, PendingAction.id == ApprovalTask.pending_action_id)
        .outerjoin(Employee, Employee.id == PendingAction.employee_id)
        .where(ApprovalTask.status == "pending").order_by(ApprovalTask.id))).all()
    return {"ok": True, "count": len(rows),
            "requests": [{"approval_id": t.id, "summary": pa.summary, "reason": t.reason,
                          "requested_by": e.name if e else None} for t, pa, e in rows],
            "note": "Approve or reject them on the 'Waiting for you' list on the desk."}


class OwedIn(BaseModel):
    who: Literal["customers", "suppliers"] = Field(
        "customers", description="customers = money owed TO us; suppliers = money WE owe.")


@tool("get_money_owed", "Who owes us money (customers) or whom we owe (suppliers), biggest first.", OwedIn, "low")
async def get_money_owed(ctx: ToolContext, db: AsyncSession, args: OwedIn) -> dict:
    if args.who == "customers":
        names = (await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "sale").distinct())).all()
        rows = [(n, await outstanding(db, n)) for n in names]
    else:
        names = (await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "purchase").distinct())).all()
        rows = [(n, await payable(db, n)) for n in names]
    rows = sorted((r for r in rows if r[1] > 0), key=lambda r: -r[1])
    return {"ok": True, "who": args.who, "total": inr(sum((r[1] for r in rows), Decimal(0))),
            "parties": [{"name": n, "amount": inr(a)} for n, a in rows]}
