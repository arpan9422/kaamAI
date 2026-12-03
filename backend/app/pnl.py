"""Profit & loss from what actually moved: sales at the price charged, cost of
goods at the average purchase cost when they left, minus expenses.
Periods follow Indian time (IST), so "today" means today in the warehouse."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Inventory, LedgerEntry, Product, Purchase, Shipment, ShipmentItem

IST = timezone(timedelta(hours=5, minutes=30))
Period = Literal["today", "week", "month", "30d"]


def period_start(period: Period, now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "30d":
        local -= timedelta(days=29)  # today plus the 29 days before
    elif period == "week":
        local -= timedelta(days=local.weekday())  # Monday
    elif period == "month":
        local = local.replace(day=1)
    return local.astimezone(UTC)


async def signed_total(db: AsyncSession, entry_type: str, start: datetime, positive: str = "debit") -> Decimal:
    """Sum of one ledger type where reversals (opposite direction) count negative."""
    sign = case((LedgerEntry.direction == positive, LedgerEntry.amount), else_=-LedgerEntry.amount)
    return Decimal(await db.scalar(select(func.coalesce(func.sum(sign), 0)).where(
        LedgerEntry.type == entry_type, LedgerEntry.created_at >= start)) or 0)


def _pct(part: Decimal, whole: Decimal) -> float | None:
    return round(float(part / whole * 100), 1) if whole else None


async def profit_and_loss(db: AsyncSession, period: Period) -> dict:
    start = period_start(period)
    revenue_expr = func.sum(ShipmentItem.quantity * func.coalesce(ShipmentItem.unit_price, 0))
    cost_expr = func.sum(ShipmentItem.quantity * func.coalesce(ShipmentItem.unit_cost, 0))
    moved = (select(ShipmentItem.product_id, func.sum(ShipmentItem.quantity), revenue_expr, cost_expr)
             .join(Shipment).where(Shipment.dispatched_at >= start, Shipment.status != "cancelled")
             .group_by(ShipmentItem.product_id))
    rows = (await db.execute(moved)).all()
    names = {p.id: (p.name, p.unit) for p in (await db.scalars(select(Product))).all()}

    revenue = sum((Decimal(r[2] or 0) for r in rows), Decimal(0))
    cogs = sum((Decimal(r[3] or 0) for r in rows), Decimal(0))
    expenses = await signed_total(db, "expense", start)
    bought = Decimal(await db.scalar(select(func.coalesce(func.sum(Purchase.total_cost), 0)).where(
        Purchase.created_at >= start, Purchase.reversed_at.is_(None))) or 0)
    gross = revenue - cogs
    by_product = sorted(
        ({"name": names[pid][0], "unit": names[pid][1], "quantity": int(q), "revenue": str(Decimal(rev or 0)),
          "profit": str(Decimal(rev or 0) - Decimal(cost or 0)),
          "margin_pct": _pct(Decimal(rev or 0) - Decimal(cost or 0), Decimal(rev or 0))}
         for pid, q, rev, cost in rows),
        key=lambda r: -Decimal(r["profit"]))
    return {"period": period, "from": start.isoformat(), "sales": str(revenue), "cost_of_goods": str(cogs),
            "gross_profit": str(gross), "gross_margin_pct": _pct(gross, revenue), "expenses": str(expenses),
            "net_profit": str(gross - expenses), "net_margin_pct": _pct(gross - expenses, revenue),
            "stock_bought": str(bought), "by_product": by_product[:8]}


async def stock_value(db: AsyncSession) -> Decimal:
    """What everything on hand cost us (at average cost)."""
    return Decimal(await db.scalar(
        select(func.coalesce(func.sum(Inventory.on_hand * Product.avg_cost), 0)).join(Product)) or 0)
