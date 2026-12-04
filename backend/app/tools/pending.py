"""Draft -> read-back -> confirm. Write tools never change business data
directly: they create a PendingAction (checked by the rules engine), and
confirm_action runs its executor.

Drafts made in the same turn form one batch ("dispatch karo aur payment bhi
likho") and are confirmed together in one transaction. A draft from an
earlier turn is replaced by any new request; a redraft for the same target
in the same turn (a correction) replaces the earlier one."""

from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.models import Employee, PendingAction
from app.rules.engine import evaluate
from app.tools.registry import Risk, ToolContext

Executor = Callable[[ToolContext, AsyncSession, dict], Awaitable[dict]]
EXECUTORS: dict[str, Executor] = {}


def executor(kind: str):
    def wrap(fn: Executor) -> Executor:
        EXECUTORS[kind] = fn
        return fn

    return wrap


async def current_employee(ctx: ToolContext, db: AsyncSession):
    """The caller as a store member (position, permissions, limits)."""
    if ctx.member is not None:
        return ctx.member
    from app.auth import load_member

    return await load_member(db, ctx.employee_id)


async def emit_action(ctx: ToolContext | None, pa: PendingAction, **extra) -> None:
    event = {"type": "pending_action", "id": pa.id, "kind": pa.kind, "summary": pa.summary,
             "risk": pa.risk, "status": pa.status, **extra}
    if ctx and ctx.emit:
        await ctx.emit(event)
    events.publish({**event, "session_id": pa.session_id, "employee_id": pa.employee_id})


async def draft(ctx: ToolContext, db: AsyncSession, *, kind: str, payload: dict, summary: str,
                risk: Risk, target: str | None = None) -> dict:
    decision = await evaluate(db, kind, payload, await current_employee(ctx, db))
    if decision.outcome == "block":
        return decision.as_result()

    turn = await ctx.state.turn()
    open_drafts = (await db.scalars(select(PendingAction).where(
        PendingAction.session_id == ctx.session_id, PendingAction.status == "draft"))).all()
    for old in open_drafts:
        same_target = old.kind == kind and (old.payload or {}).get("_target") == target
        if old.created_turn < turn or same_target:
            old.status = "superseded"
            await emit_action(ctx, old)

    payload = {**payload, "_target": target, "_approval": decision.reasons}
    pa = PendingAction(session_id=ctx.session_id, employee_id=ctx.employee_id, kind=kind,
                       payload=payload, summary=summary, risk=risk, created_turn=turn)
    db.add(pa)
    await db.flush()
    await ctx.state.set(last_pending_action_id=pa.id)
    await emit_action(ctx, pa, needs_approval=bool(decision.reasons))

    batch = [d for d in open_drafts if d.status == "draft"] + [pa]
    result = {
        "ok": True,
        "status": "needs_confirmation",
        "pending_action_id": pa.id,
        "read_back": summary,
        "instruction": "Nothing is saved yet. Read this back to the employee in their language "
                       "and ask them to confirm. Call confirm_action only after they clearly say yes.",
    }
    if decision.reasons:
        result["needs_manager_approval"] = " ".join(decision.reasons)
        result["instruction"] += (" Also tell them this needs manager approval, so after their yes "
                                  "it will be sent to the manager rather than done immediately.")
    if len(batch) > 1:
        result["batch"] = [d.summary for d in batch]
        result["instruction"] += " Read back ALL items in the batch; one yes confirms them together."
    return result


async def open_batch(ctx: ToolContext, db: AsyncSession, pending_action_id: int | None) -> list[PendingAction]:
    q = select(PendingAction).where(PendingAction.session_id == ctx.session_id)
    if pending_action_id:
        q = q.where(PendingAction.id == pending_action_id)
    else:
        q = q.where(PendingAction.status == "draft")
    return list((await db.scalars(q.order_by(PendingAction.id).with_for_update())).all())
