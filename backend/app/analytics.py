"""Operational analytics from the audit log: how the floor is using KaamAI.
Pilot scale, so events are aggregated in Python rather than with JSON SQL."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApprovalTask, AuditEvent, Employee, PendingAction, Product, Shipment, ShipmentItem
from app.pnl import IST, period_start

WRITE_TOOLS = {"create_shipment", "update_dispatch_status", "record_delivery", "record_payment", "record_expense",
               "receive_stock", "pay_supplier", "undo_transaction", "amend_pending_action"}
# Confirm guards that just mean "ask again": not a real block.
SOFT_BLOCKS = {"not_read_back", "no_spoken_yes"}
REASON_LABEL = {
    "duplicate": "Duplicate shipment", "insufficient_stock": "Not enough stock", "over_order": "More than ordered",
    "not_on_order": "Product not on order", "order_fulfilled": "Order already shipped", "over_payment": "Overpayment",
    "not_permitted": "Not allowed for role", "invalid_status": "Wrong shipment status", "invalid_category": "Bad expense type",
    "cannot_undo": "Could not undo", "invalid_amount": "Bad amount",
}


def _day(at: datetime) -> str:
    return at.astimezone(IST).date().isoformat()


async def analytics(db: AsyncSession, days: int = 14) -> dict:
    start = period_start("today") - timedelta(days=days - 1)
    names = {e.id: e.name.split()[0] for e in (await db.scalars(select(Employee))).all()}
    day_keys = [_day(start + timedelta(days=i)) for i in range(days)]
    daily = {d: {"date": d, "saved": 0, "blocked": 0, "requests": 0, "lookups": 0} for d in day_keys}
    channel = Counter()
    reasons = Counter()
    people: dict[str, Counter] = defaultdict(Counter)

    events = (await db.scalars(select(AuditEvent).where(AuditEvent.created_at >= start))).all()
    for ev in events:
        d = daily.get(_day(ev.created_at))
        if d is None:
            continue
        reason = (ev.result or {}).get("reason")
        who = names.get(ev.actor_id, "Unknown")
        if ev.status == "blocked" and reason not in SOFT_BLOCKS:
            d["blocked"] += 1
            reasons[REASON_LABEL.get(reason, (reason or "other").replace("_", " ").capitalize())] += 1
            people[who]["blocked"] += 1
        if ev.tool in WRITE_TOOLS:
            d["requests"] += 1
            channel["screen" if (ev.input or {}).get("via") == "screen" else "voice"] += 1
        elif ev.tool not in ("confirm_action", "cancel_action", "approve_action", "reject_action"):
            d["lookups"] += 1

    saved = (await db.scalars(select(PendingAction).where(
        PendingAction.status.in_(["committed", "reversed"]), PendingAction.resolved_at >= start))).all()
    for pa in saved:
        if (d := daily.get(_day(pa.resolved_at))) is not None:
            d["saved"] += 1
        people[names.get(pa.employee_id, "Unknown")]["saved"] += 1

    approvals = Counter(dict((await db.execute(
        select(ApprovalTask.status, func.count()).where(ApprovalTask.created_at >= start)
        .group_by(ApprovalTask.status))).all()))

    moved = (await db.execute(
        select(Product.name, Product.unit, func.sum(ShipmentItem.quantity)).join(ShipmentItem.product)
        .join(Shipment).where(Shipment.dispatched_at >= start, Shipment.status != "cancelled")
        .group_by(Product.name, Product.unit).order_by(func.sum(ShipmentItem.quantity).desc()).limit(6))).all()

    total_requests = sum(channel.values())
    return {
        "days": days,
        "daily": list(daily.values()),
        "totals": {k: sum(d[k] for d in daily.values()) for k in ("saved", "blocked", "requests", "lookups")},
        "channel": {"voice": channel["voice"], "screen": channel["screen"],
                    "voice_pct": round(channel["voice"] / total_requests * 100) if total_requests else None},
        "approvals": {"approved": approvals.get("approved", 0), "rejected": approvals.get("rejected", 0),
                      "pending": approvals.get("pending", 0), "failed": approvals.get("failed", 0)},
        "block_reasons": [{"reason": r, "count": c} for r, c in reasons.most_common(5)],
        "top_products": [{"name": n, "unit": u, "quantity": int(q)} for n, u, q in moved],
        "people": sorted(({"name": n, "saved": c["saved"], "blocked": c["blocked"]} for n, c in people.items()),
                         key=lambda r: -r["saved"]),
    }
