"""Undo (managers only): reverse a saved action with compensating entries.
Nothing is deleted — stock moves back, ledger entries are reversed by new
entries pointing at the originals, and the audit log keeps both."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Inventory, LedgerEntry, PendingAction, Product, Purchase, SalesOrder, Shipment
from app.money import inr
from app.rules.engine import rules
from app.tools.pending import draft, emit_action, executor
from app.tools.registry import ToolContext, tool

UNDOABLE = {"create_shipment", "update_dispatch_status", "record_delivery", "record_payment",
            "record_expense", "pay_supplier", "receive_stock"}


class UndoIn(BaseModel):
    pending_action_id: int | None = Field(None, description="Which saved action to undo (from the desk list).")
    shipment_id: int | None = Field(None, description="Undo the shipment with this number.")
    reason: str | None = Field(None, description="Why it is being undone, e.g. 'wrong quantity'.")


async def _target(db: AsyncSession, args: UndoIn) -> PendingAction | None:
    q = select(PendingAction).where(PendingAction.kind.in_(UNDOABLE),
                                    PendingAction.status.in_(["committed", "reversed"]))
    if args.pending_action_id:
        return await db.scalar(q.where(PendingAction.id == args.pending_action_id))
    if args.shipment_id:
        rows = (await db.scalars(q.where(PendingAction.kind.in_(
            ["create_shipment", "update_dispatch_status", "record_delivery"])).order_by(PendingAction.id.desc()))).all()
        return next((pa for pa in rows if (pa.result or {}).get("shipment_id") == args.shipment_id), None)
    return await db.scalar(q.where(PendingAction.status == "committed").order_by(PendingAction.id.desc()).limit(1))


async def _sale_entry(db: AsyncSession, shipment_id: int) -> LedgerEntry | None:
    entry = await db.scalar(select(LedgerEntry).where(LedgerEntry.type == "sale", LedgerEntry.shipment_id == shipment_id,
                                                      LedgerEntry.reverses_id.is_(None)))
    if entry and await db.scalar(select(LedgerEntry.id).where(LedgerEntry.reverses_id == entry.id)):
        return None  # already reversed
    return entry


async def _plan(db: AsyncSession, pa: PendingAction) -> tuple[str | None, str]:
    """(problem, what will happen) for undoing this action."""
    r = pa.result or {}
    if pa.kind in ("create_shipment", "update_dispatch_status", "record_delivery"):
        s = await db.get(Shipment, r.get("shipment_id"))
        if not s:
            return "That shipment no longer exists.", ""
        if pa.kind == "record_delivery":
            if s.status not in ("delivered", "failed"):
                return f"Shipment {s.id} is {s.status} now, not delivered.", ""
            return None, f"shipment {s.id} goes back to 'on the way'"
        if s.status in ("delivered", "failed"):
            return (f"Shipment {s.id} is already {s.status}. Record a return instead of undoing it.", "")
        if s.status == "cancelled":
            return f"Shipment {s.id} is already cancelled.", ""
        units = ", ".join(f"{i.quantity} {i.product.unit} {i.product.name}" for i in s.items)
        sale = await _sale_entry(db, s.id)
        money = f" and reverse the {inr(sale.amount)} charged to {sale.party}" if sale else ""
        if pa.kind == "update_dispatch_status":
            if s.status != "dispatched":
                return f"Shipment {s.id} is {s.status}; only a dispatch can be undone here.", ""
            return None, f"shipment {s.id} goes back to packed ({units} reserved again){money}"
        return None, f"cancel shipment {s.id} and put {units} back in stock{money}"
    if pa.kind in ("record_payment", "record_expense", "pay_supplier"):
        entry = await db.get(LedgerEntry, r.get("ledger_entry_id"))
        if not entry:
            return "Could not find the ledger entry for that action.", ""
        if await db.scalar(select(LedgerEntry.id).where(LedgerEntry.reverses_id == entry.id)):
            return "That entry has already been reversed.", ""
        return None, f"reverse the {inr(entry.amount)} {entry.type.replace('_', ' ')} entry for {entry.party}"
    if pa.kind == "receive_stock":
        purchase = await db.get(Purchase, r.get("purchase_id"))
        if not purchase or purchase.reversed_at:
            return "That purchase was not found or is already reversed.", ""
        available = await db.scalar(select(func.sum(Inventory.on_hand - Inventory.reserved))
                                    .where(Inventory.product_id == purchase.product_id)) or 0
        if available < purchase.quantity:
            return (f"Only {available} {purchase.product.unit} of {purchase.product.name} are left; "
                    f"the {purchase.quantity} received have partly gone out already.", "")
        money = f" and reverse {inr(purchase.total_cost)} owed to {purchase.supplier}" if purchase.supplier else ""
        return None, f"remove {purchase.quantity} {purchase.product.unit} {purchase.product.name} from stock{money}"
    return f"{pa.kind.replace('_', ' ')} can't be undone.", ""


@tool("undo_transaction",
      "Managers only: undo a saved action (shipment, dispatch, delivery, payment, expense, supplier payment, "
      "stock receipt) with reversing entries. Read back; done only after confirmation.",
      UndoIn, "high")
async def undo_transaction(ctx: ToolContext, db: AsyncSession, args: UndoIn) -> dict:
    pa = await _target(db, args)
    if not pa:
        return {"ok": False, "status": "not_found", "error": "No saved action matches. Say which one to undo."}
    if pa.status == "reversed":
        return {"ok": False, "status": "blocked", "reason": "already_reversed", "error": "That was already undone."}
    window = rules()["undo_window_days"]
    if pa.resolved_at and pa.resolved_at < datetime.now(UTC) - timedelta(days=window):
        return {"ok": False, "status": "blocked", "reason": "too_old",
                "error": f"Only actions from the last {window} days can be undone. Correct it with a new entry."}
    problem, effect = await _plan(db, pa)
    if problem:
        return {"ok": False, "status": "blocked", "reason": "cannot_undo", "error": problem}
    summary = f"Undo: {pa.summary} This will {effect}." + (f" Reason: {args.reason}." if args.reason else "")
    return await draft(ctx, db, kind="undo_transaction", risk="high", summary=summary, target=f"undo:{pa.id}",
                       payload={"target_id": pa.id, "reason": args.reason})


@executor("undo_transaction")
async def commit_undo(ctx: ToolContext, db: AsyncSession, p: dict) -> dict:
    pa = await db.get(PendingAction, p["target_id"], with_for_update=True)
    problem, effect = await _plan(db, pa)
    if problem or pa.status != "committed":
        return {"ok": False, "status": "blocked", "error": problem or "That was already undone."}
    r = pa.result or {}
    now = datetime.now(UTC)

    if pa.kind in ("create_shipment", "update_dispatch_status"):
        s = await db.get(Shipment, r["shipment_id"], with_for_update=True)
        for item in s.items:
            inv = await db.scalar(select(Inventory).where(Inventory.product_id == item.product_id,
                                                          Inventory.location == item.location)
                                  .with_for_update(of=Inventory))
            if s.status == "dispatched":
                inv.on_hand += item.quantity          # goods come back
                if pa.kind == "update_dispatch_status":
                    inv.reserved += item.quantity     # ...and stay packed for this shipment
            else:
                inv.reserved -= item.quantity         # packed only: release the reservation
        if sale := await _sale_entry(db, s.id):
            db.add(_reversal(sale, ctx))
        if pa.kind == "update_dispatch_status":
            s.status, s.dispatched_at = "created", None
        else:
            s.status = "cancelled"
        await _refresh_order(db, s.order_ref)
    elif pa.kind == "record_delivery":
        s = await db.get(Shipment, r["shipment_id"], with_for_update=True)
        s.status = "dispatched"
    elif pa.kind in ("record_payment", "record_expense", "pay_supplier"):
        db.add(_reversal(await db.get(LedgerEntry, r["ledger_entry_id"]), ctx))
    elif pa.kind == "receive_stock":
        purchase = await db.get(Purchase, r["purchase_id"])  # its product row is locked just below
        product = await db.get(Product, purchase.product_id, with_for_update=True)
        held = await db.scalar(select(func.sum(Inventory.on_hand)).where(Inventory.product_id == product.id)) or 0
        inv = await db.scalar(select(Inventory).where(Inventory.product_id == product.id,
                                                      Inventory.location == purchase.location)
                              .with_for_update(of=Inventory))
        inv.on_hand -= purchase.quantity
        later = await db.scalar(select(Purchase.id).where(
            Purchase.product_id == product.id, Purchase.id > purchase.id, Purchase.reversed_at.is_(None)).limit(1))
        rest = held - purchase.quantity
        if later is None and r.get("prev_avg_cost"):
            product.avg_cost = Decimal(r["prev_avg_cost"])  # nothing bought since: exact restore
        elif rest > 0:
            back = (product.avg_cost * held - purchase.unit_cost * purchase.quantity) / rest
            if back > 0:
                product.avg_cost = back.quantize(Decimal("0.01"))
        purchase.reversed_at = now
        if r.get("ledger_entry_id"):
            db.add(_reversal(await db.get(LedgerEntry, r["ledger_entry_id"]), ctx))

    pa.status = "reversed"
    pa.result = {**r, "reversed_at": now.isoformat(), "reversed_by": ctx.employee_id, "reason": p.get("reason")}
    await db.flush()
    await emit_action(None, pa)
    return {"ok": True, "status": "committed", "undone_id": pa.id, "message": f"Undone: {effect}."}


def _reversal(entry: LedgerEntry, ctx: ToolContext) -> LedgerEntry:
    return LedgerEntry(type=entry.type, party=entry.party, amount=entry.amount,
                       direction="credit" if entry.direction == "debit" else "debit",
                       shipment_id=entry.shipment_id, reverses_id=entry.id, created_by=ctx.employee_id)


async def _refresh_order(db: AsyncSession, order_ref: str | None) -> None:
    from app.tools.shipment import _refresh_order_status

    if order_ref and await db.scalar(select(SalesOrder.id).where(SalesOrder.order_ref == order_ref)):
        await _refresh_order_status(db, order_ref)
