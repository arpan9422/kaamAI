"""Ledger: customer payments, expenses and balances. Sales are written
automatically when a shipment for an order is committed."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process
from rapidfuzz.utils import default_process
from app.money import inr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerEntry, SalesOrder
from app.rules.engine import outstanding, rules
from app.tools.pending import draft, executor
from app.tools.registry import ToolContext, WriteArgs, tool


async def resolve_customer(db: AsyncSession, spoken: str) -> tuple[str | None, list[str]]:
    names = sorted(set((await db.scalars(select(SalesOrder.customer))).all())
                   | set((await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "sale"))).all()))
    ranked = process.extract(spoken, names, scorer=fuzz.WRatio, processor=default_process, limit=3)
    if ranked and ranked[0][1] >= 85 and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 8):
        return ranked[0][0], []
    return None, [n for n, score, _ in ranked if score >= 55]


def _unknown_party(spoken: str, candidates: list[str]) -> dict:
    if candidates:
        return {"ok": False, "status": "needs_clarification",
                "question": f"Which customer is '{spoken}'? Offer these.", "candidates": candidates}
    return {"ok": False, "status": "not_found", "error": f"No customer called '{spoken}'."}


class BalanceIn(BaseModel):
    party: str = Field(description="Customer name as spoken, e.g. 'Sharma ji', 'Patil kirana'.")


@tool("get_balance", "How much a customer owes (outstanding balance).", BalanceIn, "low")
async def get_balance(ctx: ToolContext, db: AsyncSession, args: BalanceIn) -> dict:
    party, candidates = await resolve_customer(db, args.party)
    if not party:
        return _unknown_party(args.party, candidates)
    return {"ok": True, "party": party, "outstanding": str(await outstanding(db, party))}


class PaymentIn(WriteArgs):
    party: str = Field(description="Customer who paid, as spoken.")
    amount: float = Field(gt=0, description="Amount received in rupees.")
    mode: Literal["cash", "upi", "cheque", "bank"] = Field("cash", description="How they paid.")
    reference: str | None = Field(None, description="UPI / cheque reference if said.")


@tool("record_payment", "Draft a payment received from a customer. Read back; saved only after confirm_action.",
      PaymentIn, "high")
async def record_payment(ctx: ToolContext, db: AsyncSession, args: PaymentIn) -> dict:
    party, candidates = await resolve_customer(db, args.party)
    if not party:
        return _unknown_party(args.party, candidates)
    amount = Decimal(str(args.amount)).quantize(Decimal("0.01"))
    summary = f"Record payment of {inr(amount)} by {args.mode} from {party}" + (
        f" (ref {args.reference})" if args.reference else "") + "."
    return await draft(ctx, db, kind="record_payment", risk="high", summary=summary, target=f"payment:{party}",
                       payload={"party": party, "amount": str(amount), "mode": args.mode,
                                "reference": args.reference,
                                "_args": args.model_dump(exclude={"uncertain_fields"})})


@executor("record_payment")
async def commit_payment(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    entry = LedgerEntry(type="payment", party=p["party"], amount=Decimal(p["amount"]), direction="credit",
                        created_by=ctx.employee_id)
    db.add(entry)
    await db.flush()
    left = await outstanding(db, p["party"])
    return {"ok": True, "status": "committed", "ledger_entry_id": entry.id,
            "message": f"Payment of {inr(Decimal(p['amount']))} from {p['party']} recorded. "
                       f"{inr(left)} still outstanding."}


class ExpenseIn(WriteArgs):
    category: str = Field(description="One of: " + ", ".join(rules()["expense_categories"]) + ".")
    amount: float = Field(gt=0, description="Amount paid in rupees.")
    paid_to: str | None = Field(None, description="Who was paid, e.g. a driver or vendor.")
    note: str | None = None


@tool("record_expense", "Draft an expense paid by the warehouse (fuel, labour, transport...). Read back first.",
      ExpenseIn, "high")
async def record_expense(ctx: ToolContext, db: AsyncSession, args: ExpenseIn) -> dict:
    category = args.category.strip().lower()
    amount = Decimal(str(args.amount)).quantize(Decimal("0.01"))
    summary = f"Record {category} expense of {inr(amount)}" + (
        f" paid to {args.paid_to}" if args.paid_to else "") + (f" ({args.note})" if args.note else "") + "."
    return await draft(ctx, db, kind="record_expense", risk="high", summary=summary,
                       target=f"expense:{category}:{args.paid_to}",
                       payload={"category": category, "amount": str(amount), "paid_to": args.paid_to,
                                "note": args.note, "_args": args.model_dump(exclude={"uncertain_fields"})})


@executor("record_expense")
async def commit_expense(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    entry = LedgerEntry(type="expense", party=p["paid_to"] or p["category"], amount=Decimal(p["amount"]),
                        direction="debit", created_by=ctx.employee_id)
    db.add(entry)
    await db.flush()
    return {"ok": True, "status": "committed", "ledger_entry_id": entry.id,
            "message": f"{p['category'].title()} expense of {inr(Decimal(p['amount']))} recorded."}




# ---------------------------------------------------------------- profit & loss (managers)

class ProfitIn(BaseModel):
    period: Literal["today", "week", "month", "30d"] = Field("today", description="today, this week, this month, or the last 30 days.")


@tool("get_profit",
      "Profit & loss for today, this week or this month: sales, cost of goods, gross and net profit. Managers only.",
      ProfitIn, "low")
async def get_profit(ctx: ToolContext, db: AsyncSession, args: ProfitIn) -> dict:
    from app.models import Employee
    from app.pnl import profit_and_loss
    from app.rules.engine import is_approver

    if not is_approver(await db.get(Employee, ctx.employee_id) if ctx.employee_id else None):
        return {"ok": False, "status": "blocked", "reason": "not_permitted",
                "error": "Profit figures are for managers only."}
    return {"ok": True, **await profit_and_loss(db, args.period)}
