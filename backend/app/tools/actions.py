"""confirm_action / cancel_action / amend_pending_action: the only path from a
draft to a real write. A confirm commits the whole open batch in one
transaction (all or nothing); items over policy go to the manager instead."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.config import get_settings
from app.confirm import is_affirmative
from app.models import ApprovalTask, PendingAction
from app.rules.engine import evaluate
from app.tools.pending import EXECUTORS, current_employee, emit_action, open_batch
from app.tools.registry import TOOLS, ToolContext, tool


class ActionIn(BaseModel):
    pending_action_id: int | None = Field(None, description="Id from the read-back. Omit for the whole current draft batch.")


@tool("confirm_action",
      "Commit the drafted action(s) AFTER you read them back and the employee clearly said yes (haan / ho / yes).",
      ActionIn, "high")
async def confirm_action(ctx: ToolContext, db: AsyncSession, args: ActionIn) -> dict:
    batch = await open_batch(ctx, db, args.pending_action_id)
    if not batch:
        return {"ok": False, "status": "blocked", "error": "There is no drafted action to confirm."}
    done = [pa for pa in batch if pa.status != "draft"]
    if done:
        pa = done[0]
        return {"ok": pa.status == "committed", "status": "blocked",
                "error": f"Action {pa.id} is already {pa.status.replace('_', ' ')}.", "result": pa.result}

    summaries = [pa.summary for pa in batch]
    # A tap on the challan's Confirm button is an explicit yes on the summary the
    # employee is looking at, so the spoken read-back checks don't apply to it.
    tapped = bool(ctx.extra.get("tapped_confirm"))
    turn = await ctx.state.turn()
    if not tapped and any(pa.created_turn >= turn for pa in batch):
        return {"ok": False, "status": "blocked", "reason": "not_read_back",
                "error": "Read the summary back to the employee and wait for their answer first.",
                "read_back": summaries}
    heard = ctx.user_utterance()
    if not tapped and get_settings().strict_confirm and not is_affirmative(heard):
        return {"ok": False, "status": "blocked", "reason": "no_spoken_yes",
                "error": f"The employee's last words ('{heard}') were not a clear yes. "
                         "Ask them to confirm again, or cancel.", "read_back": summaries}

    employee = await current_employee(ctx, db)
    committed: list[tuple[PendingAction, dict]] = []
    to_manager: list[tuple[PendingAction, list[str]]] = []

    # All-or-nothing: run every executor inside one savepoint.
    savepoint = await db.begin_nested()
    for pa in batch:
        decision = await evaluate(db, pa.kind, pa.payload, employee)
        if decision.outcome == "block":
            await savepoint.rollback()
            return {**decision.as_result(), "failed_item": summaries[batch.index(pa)],
                    "note": "Nothing in this batch was saved."}
        if decision.outcome == "approval":
            to_manager.append((pa, decision.reasons))
            continue
        result = await EXECUTORS[pa.kind](ctx, db, pa.payload)
        if not result.get("ok"):
            failed = summaries[batch.index(pa)]
            await savepoint.rollback()
            return {**result, "failed_item": failed, "note": "Nothing in this batch was saved."}
        committed.append((pa, result))
    await savepoint.commit()

    now = datetime.now(UTC)
    results = []
    for pa, result in committed:
        pa.status, pa.result, pa.resolved_at = "committed", result, now
        await emit_action(ctx, pa, result=result)
        results.append(result)
    for pa, reasons in to_manager:
        pa.status = "awaiting_approval"
        task = ApprovalTask(pending_action_id=pa.id, reason=" ".join(reasons))
        db.add(task)
        await db.flush()
        await emit_action(ctx, pa, approval_id=task.id, reason=task.reason)
        events.publish({"type": "approval", "id": task.id, "status": "pending", "summary": pa.summary,
                        "reason": task.reason, "employee_id": pa.employee_id})
        results.append({"ok": True, "status": "sent_for_approval", "approval_id": task.id,
                        "message": f"Sent to the manager for approval: {pa.summary} ({task.reason})"})

    if len(results) == 1:
        return results[0]
    return {"ok": True, "status": "committed" if committed else "sent_for_approval", "results": results,
            "message": " ".join(r.get("message", "") for r in results).strip()}


@tool("cancel_action", "Cancel the drafted action(s) when the employee says no or changes their mind.",
      ActionIn, "low")
async def cancel_action(ctx: ToolContext, db: AsyncSession, args: ActionIn) -> dict:
    batch = [pa for pa in await open_batch(ctx, db, args.pending_action_id) if pa.status == "draft"]
    if not batch:
        return {"ok": False, "status": "not_found", "error": "No drafted action to cancel."}
    for pa in batch:
        pa.status, pa.resolved_at = "cancelled", datetime.now(UTC)
        await emit_action(ctx, pa)
    return {"ok": True, "status": "cancelled", "message": "Cancelled: " + " ".join(pa.summary for pa in batch)}


class AmendIn(BaseModel):
    pending_action_id: int | None = Field(None, description="Draft to change. Omit for the latest draft.")
    quantity: int | None = Field(None, gt=0, description="New quantity, e.g. 'iska quantity 35 kar do'.")
    product: str | None = Field(None, description="New product, as spoken.")
    item_index: int = Field(0, ge=0, description="Which line to change when there are several (0 = first).")
    destination: str | None = Field(None, description="New destination.")
    amount: float | None = Field(None, gt=0, description="New amount in rupees, for payments and expenses.")


@tool("amend_pending_action",
      "Change one detail of the current draft without starting over (voice correction). Returns a new read-back.",
      AmendIn, "medium")
async def amend_pending_action(ctx: ToolContext, db: AsyncSession, args: AmendIn) -> dict:
    drafts = [pa for pa in await open_batch(ctx, db, args.pending_action_id) if pa.status == "draft"]
    if not drafts:
        return {"ok": False, "status": "not_found", "error": "There is no draft to change."}
    pa = drafts[-1]
    original = dict(pa.payload.get("_args") or {})
    if not original or pa.kind not in TOOLS:
        return {"ok": False, "status": "error",
                "error": f"This {pa.kind.replace('_', ' ')} can't be changed in place; draft it again."}

    if "items" in original:
        items = [dict(i) for i in original["items"]]
        if args.item_index >= len(items):
            return {"ok": False, "status": "error", "error": f"There are only {len(items)} item(s)."}
        if args.quantity is not None:
            items[args.item_index]["quantity"] = args.quantity
        if args.product is not None:
            items[args.item_index]["product"] = args.product
        original["items"] = items
    if args.destination is not None:
        original["destination"] = args.destination
    if args.amount is not None and "amount" in original:
        original["amount"] = args.amount

    t = TOOLS[pa.kind]
    # Redrafting replaces this draft (same target) and returns a fresh read-back.
    result = await t.handler(ctx, db, t.input_model.model_validate(original))
    if result.get("status") == "needs_confirmation":
        result["amended_from"] = pa.summary
    return result
