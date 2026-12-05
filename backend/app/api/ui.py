"""Tap-to-do: the floor screen's buttons and forms run the same tools as
voice — same drafts, rules, approvals and audit log. When the employee also
has a live voice session, these calls join it, so a draft made by tapping
can be confirmed by saying "haan" and vice versa, and the agent is told."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import events
from app.auth import User, current_user
from app.session_state import SessionState
from app.tools import ToolContext, execute

router = APIRouter(prefix="/api/ui")
Me = Annotated[User, Depends(current_user)]

UI_TOOLS = {"create_shipment", "update_dispatch_status", "record_delivery", "record_payment", "undo_transaction",
            "record_expense", "receive_stock", "pay_supplier", "amend_pending_action", "check_stock",
            "get_balance", "get_last_price", "create_order"}


class UiIn(BaseModel):
    session_id: str | None = None  # any employee_id sent by the browser is ignored


class ToolIn(UiIn):
    tool: str
    args: dict = {}
    # First draft of a new form: older drafts in this session are replaced, not batched with it.
    new_request: bool = False


class ActionIn(UiIn):
    pending_action_id: int | None = None


async def _context(body: UiIn, user: User, tapped: bool = False) -> tuple[ToolContext, list[dict], events.LiveSession | None]:
    session_id = body.session_id or f"ui-{uuid.uuid4().hex}"
    state = SessionState(session_id)
    owner = await state.get_int("employee_id")
    if owner is None:
        await state.init(user.id)
    elif owner != user.id:
        raise HTTPException(403, "That session belongs to someone else.")

    live = await events.find_session(session_id)
    collected: list[dict] = []

    async def emit(ev: dict) -> None:
        if ev.get("type") == "pending_action":  # the challan's events; tool results stay server-side
            collected.append(ev)
        if live:
            await live.emit(ev)

    ctx = ToolContext(session_id=session_id, employee_id=user.id, state=state,
                      emit=emit, extra={"tapped_confirm": tapped}, member=user)
    return ctx, collected, live


@router.post("/tool")
async def run_tool(body: ToolIn, user: Me) -> dict:
    if body.tool not in UI_TOOLS:
        raise HTTPException(400, f"{body.tool} can't be run from the screen.")
    ctx, collected, live = await _context(body, user)
    if body.new_request:
        await ctx.state.next_turn()
    result = await execute(ctx, body.tool, {**body.args, "via": "screen"})
    if live and result.get("status") == "needs_confirmation":
        await live.say(f"(System update, not from the employee: they filled a form on screen. Draft: "
                       f"{result['read_back']} Tell them in one short sentence to tap Confirm or say haan. "
                       "Do not call confirm_action unless they say yes.)")
    return {"session_id": ctx.session_id, "result": result, "events": collected}


@router.post("/confirm")
async def confirm(body: ActionIn, user: Me) -> dict:
    ctx, collected, live = await _context(body, user, tapped=True)
    result = await execute(ctx, "confirm_action", {"pending_action_id": body.pending_action_id, "via": "screen"})
    if live:
        await live.say(f"(System update, not from the employee: they tapped Confirm on screen. Result: "
                       f"{result.get('message') or result.get('error') or result.get('status')} "
                       "Acknowledge in a few words.)")
    return {"session_id": ctx.session_id, "result": result, "events": collected}


@router.post("/cancel")
async def cancel(body: ActionIn, user: Me) -> dict:
    ctx, collected, live = await _context(body, user)
    result = await execute(ctx, "cancel_action", {"pending_action_id": body.pending_action_id, "via": "screen"})
    if live and result.get("ok"):
        await live.say("(System update, not from the employee: they tapped Cancel on screen. "
                       "Acknowledge in a few words.)")
    return {"session_id": ctx.session_id, "result": result, "events": collected}
