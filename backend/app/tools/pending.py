"""Draft -> read-back -> confirm. Write tools never change business data
directly: they create a PendingAction, and confirm_action runs its executor."""

from collections.abc import Awaitable, Callable

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PendingAction
from app.tools.registry import Risk, ToolContext

Executor = Callable[[ToolContext, AsyncSession, dict], Awaitable[dict]]
EXECUTORS: dict[str, Executor] = {}


def executor(kind: str):
    def wrap(fn: Executor) -> Executor:
        EXECUTORS[kind] = fn
        return fn

    return wrap


async def draft(ctx: ToolContext, db: AsyncSession, *, kind: str, payload: dict,
                summary: str, risk: Risk) -> dict:
    # One open draft per conversation: a new request replaces the old one.
    await db.execute(
        update(PendingAction)
        .where(PendingAction.session_id == ctx.session_id, PendingAction.status == "draft")
        .values(status="superseded")
    )
    pa = PendingAction(session_id=ctx.session_id, employee_id=ctx.employee_id, kind=kind,
                       payload=payload, summary=summary, risk=risk,
                       created_turn=await ctx.state.turn())
    db.add(pa)
    await db.flush()
    await ctx.state.set(last_pending_action_id=pa.id)
    if ctx.emit:
        await ctx.emit({"type": "pending_action", "id": pa.id, "kind": kind,
                        "summary": summary, "risk": risk, "status": "draft"})
    return {
        "ok": True,
        "status": "needs_confirmation",
        "pending_action_id": pa.id,
        "read_back": summary,
        "instruction": "Nothing is saved yet. Read this back to the employee in their language "
                       "and ask them to confirm. Call confirm_action only after they clearly say yes.",
    }


async def latest_draft(ctx: ToolContext, db: AsyncSession, pending_action_id: int | None,
                       lock: bool = False) -> PendingAction | None:
    q = select(PendingAction).where(PendingAction.session_id == ctx.session_id)
    if pending_action_id:
        q = q.where(PendingAction.id == pending_action_id)
    else:
        q = q.where(PendingAction.status == "draft").order_by(PendingAction.id.desc()).limit(1)
    if lock:
        q = q.with_for_update()
    return await db.scalar(q)
