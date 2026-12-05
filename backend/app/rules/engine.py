"""Deterministic business rules. Gemini decides *what* to do; this decides
*whether it is allowed*: allow, needs manager approval, or blocked."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from app.money import inr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerEntry, SalesOrder, Shipment, ShipmentItem, Store
from app.permissions import ACTION_PERMISSION, PERMISSIONS, Member
from app.tenancy import store_or_none

RULES_FILE = Path(__file__).with_name("rules.yaml")

Outcome = Literal["allow", "approval", "block"]


@lru_cache
def rules() -> dict:
    """The defaults every store starts from (rules.yaml)."""
    return yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))


async def store_rules(db: AsyncSession) -> dict:
    """rules.yaml with this store's own settings on top (limits, restricted items...)."""
    base = dict(rules())
    sid = store_or_none()
    store = await db.get(Store, sid) if sid else None
    for key, value in ((store.settings or {}) if store else {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **value}
        else:
            base[key] = value
    return base


def action_value(kind: str, p: dict) -> Decimal:
    """Rupee size of an action, to compare with what an approver may approve."""
    for key in ("value", "amount"):
        if p.get(key) not in (None, ""):
            return Decimal(str(p[key]))
    return Decimal(0)


@dataclass
class Decision:
    outcome: Outcome = "allow"
    code: str | None = None
    reasons: list[str] = field(default_factory=list)

    def block(self, code: str, reason: str) -> "Decision":
        self.outcome, self.code = "block", code
        self.reasons = [reason]
        return self

    def needs_approval(self, reason: str) -> None:
        if self.outcome == "allow":
            self.outcome, self.code = "approval", "needs_approval"
        if self.outcome == "approval":
            self.reasons.append(reason)

    def as_result(self) -> dict:
        return {"ok": False, "status": "blocked", "reason": self.code, "error": " ".join(self.reasons)}


def is_approver(member: Member | None, value: Decimal | None = None) -> bool:
    """May approve (an action of this size): holds "approve" and it is within approve_up_to."""
    if not member or not member.can("approve"):
        return False
    cap = member.limit("approve_up_to")
    return member.is_owner or cap is None or value is None or value <= cap


def _limit(r: dict, member: Member | None, key: str) -> Decimal:
    """The position's own limit if it has one, else the store's (already merged into r)."""
    own = member.limits.get(key) if member else None
    return own if own is not None else Decimal(str(r["approval_limits"][key]))


async def evaluate(db: AsyncSession, kind: str, payload: dict, member: Member | None,
                   *, approved: bool = False) -> Decision:
    d = Decision()
    needed = ACTION_PERMISSION.get(kind)
    if needed and member is not None and not member.can(needed):
        return d.block("not_permitted", f"A {member.position} can't {PERMISSIONS[needed][1].lower()} "
                                        "here. Ask a manager.")

    check = _CHECKS.get(kind)
    if check:
        await check(db, payload, d, await store_rules(db), member)

    # Approvers (within their own limit) and already-approved actions skip approval, never blocks.
    if d.outcome == "approval" and (approved or is_approver(member, action_value(kind, payload))):
        d.outcome, d.code, d.reasons = "allow", None, []
    return d


# ---------------------------------------------------------------- shipments

async def _check_shipment(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    order_ref = p.get("order_ref")
    if order_ref:
        order = await db.scalar(select(SalesOrder).where(SalesOrder.order_ref == order_ref))
        shipped = await _shipped_by_product(db, order_ref)

        # Duplicate: same order and same items shipped very recently.
        since = datetime.now(UTC) - timedelta(minutes=r["duplicate_window_minutes"])
        recent = (await db.scalars(
            select(Shipment).where(Shipment.order_ref == order_ref, Shipment.status != "cancelled",
                                   Shipment.created_at >= since).order_by(Shipment.id.desc()))).all()
        wanted = sorted((l["product_id"], l["quantity"]) for l in p["lines"])
        for s in recent:
            if sorted((i.product_id, i.quantity) for i in s.items) == wanted:
                mins = int((datetime.now(UTC) - s.created_at).total_seconds() // 60)
                ago = "just now" if mins < 1 else "a minute ago" if mins == 1 else f"{mins} minutes ago"
                d.block("duplicate", f"Looks like a duplicate: the same items for order {order_ref} "
                                     f"already went out as shipment {s.id} {ago}.")
                return

        ordered = {l.product_id: l.quantity for l in order.lines} if order else {}
        for line in p["lines"]:
            if line["product_id"] not in ordered:
                d.block("not_on_order", f"{line['name']} is not on order {order_ref}.")
                return
            remaining = ordered[line["product_id"]] - shipped.get(line["product_id"], 0)
            if remaining <= 0:
                d.block("order_fulfilled", f"Order {order_ref} has already been fully shipped for {line['name']}.")
                return
            if line["quantity"] > remaining:
                d.block("over_order", f"Order {order_ref} has only {remaining} {line['unit']} of "
                                      f"{line['name']} left to ship, not {line['quantity']}.")
                return

    for line in p["lines"]:
        reason = (r.get("restricted_skus") or {}).get(line["sku"])
        if reason:
            d.needs_approval(f"{reason} Manager approval needed.")
    limit = _limit(r, member, "dispatch_value")
    if Decimal(p.get("value", "0")) > limit:
        d.needs_approval(f"Value {inr(Decimal(p['value']))} is above the {inr(limit)} limit.")


async def _shipped_by_product(db: AsyncSession, order_ref: str) -> dict[int, int]:
    rows = await db.execute(
        select(ShipmentItem.product_id, func.sum(ShipmentItem.quantity)).join(Shipment)
        .where(Shipment.order_ref == order_ref, Shipment.status != "cancelled")
        .group_by(ShipmentItem.product_id))
    return {pid: int(q) for pid, q in rows}


# ---------------------------------------------------------------- ledger

async def outstanding(db: AsyncSession, party: str) -> Decimal:
    rows = await db.execute(
        select(LedgerEntry.direction, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.party == party, LedgerEntry.type.in_(["sale", "payment", "reversal", "opening_due"]))
        .group_by(LedgerEntry.direction))
    totals = {direction: amount or Decimal(0) for direction, amount in rows}
    return totals.get("debit", Decimal(0)) - totals.get("credit", Decimal(0))


async def _check_payment(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    amount = Decimal(p["amount"])
    if amount <= 0:
        d.block("invalid_amount", "Payment amount must be more than zero.")
        return
    due = await outstanding(db, p["party"])
    if amount > due:
        d.block("over_payment", f"{p['party']} owes only {inr(due)}; {inr(amount)} is more than "
                                "the outstanding balance. Check the amount.")
        return
    limit = _limit(r, member, "payment_amount")
    if amount > limit:
        d.needs_approval(f"Payment of {inr(amount)} is above the {inr(limit)} limit.")


async def _check_expense(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    amount = Decimal(p["amount"])
    if amount <= 0:
        d.block("invalid_amount", "Expense amount must be more than zero.")
        return
    if p["category"] not in r["expense_categories"]:
        d.block("invalid_category", f"Unknown expense category '{p['category']}'.")
        return
    limit = _limit(r, member, "expense_amount")
    if amount > limit:
        d.needs_approval(f"Expense of {inr(amount)} is above the {inr(limit)} limit.")


async def _check_receive(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    if p["quantity"] <= 0:
        d.block("invalid_quantity", "Quantity received must be more than zero.")
        return
    if Decimal(p["unit_cost"]) <= 0:
        d.block("invalid_rate", "The purchase rate must be more than zero.")
        return
    jump = p.get("change_pct")
    if jump is not None and jump > r["price_jump_pct"]:
        d.needs_approval(f"Rate is {jump:.0f}% higher than the last purchase ({inr(Decimal(p['last_cost']))}).")
    if jump is not None and jump < -r["price_drop_pct"]:
        d.needs_approval(f"Rate is {-jump:.0f}% lower than the last purchase ({inr(Decimal(p['last_cost']))}). "
                         "Check it is not a typo.")
    sell = Decimal(p.get("selling_price") or 0)
    if sell and Decimal(p["unit_cost"]) >= sell:
        d.needs_approval(f"Buying at {inr(Decimal(p['unit_cost']))} is not below our selling price of {inr(sell)}; "
                         "we would sell at a loss.")
    limit = _limit(r, member, "receive_value")
    if Decimal(p["value"]) > limit:
        d.needs_approval(f"Purchase worth {inr(Decimal(p['value']))} is above the {inr(limit)} limit.")


async def payable(db: AsyncSession, supplier: str) -> Decimal:
    """What we owe a supplier: purchases (credit) minus what we paid them (debit)."""
    rows = await db.execute(
        select(LedgerEntry.direction, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.party == supplier, LedgerEntry.type.in_(["purchase", "supplier_payment", "opening_payable"]))
        .group_by(LedgerEntry.direction))
    totals = {direction: amount or Decimal(0) for direction, amount in rows}
    return totals.get("credit", Decimal(0)) - totals.get("debit", Decimal(0))


async def _check_supplier_payment(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    amount = Decimal(p["amount"])
    if amount <= 0:
        d.block("invalid_amount", "Payment amount must be more than zero.")
        return
    owed = await payable(db, p["supplier"])
    if amount > owed:
        d.block("over_payment", f"We owe {p['supplier']} only {inr(owed)}; {inr(amount)} is more than that.")
        return
    limit = _limit(r, member, "supplier_payment")
    if amount > limit:
        d.needs_approval(f"Supplier payment of {inr(amount)} is above the {inr(limit)} limit.")


async def _check_order(db: AsyncSession, p: dict, d: Decision, r: dict, member: Member | None) -> None:
    if not p.get("lines") or any(l["quantity"] <= 0 for l in p["lines"]):
        d.block("invalid_quantity", "Every item on an order needs a quantity above zero.")
        return
    for line in p["lines"]:
        reason = (r.get("restricted_skus") or {}).get(line["sku"])
        if reason:
            d.needs_approval(f"{reason} Manager approval needed.")
    if r.get("orders_need_approval", True):
        new = " for a new customer" if p.get("new_customer") else ""
        d.needs_approval(f"New orders{new} need a manager's approval.")


_CHECKS = {
    "create_order": _check_order,
    "create_shipment": _check_shipment,
    "record_payment": _check_payment,
    "record_expense": _check_expense,
    "receive_stock": _check_receive,
    "pay_supplier": _check_supplier_payment,
}
