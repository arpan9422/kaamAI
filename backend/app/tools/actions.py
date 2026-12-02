"""confirm_action / cancel_action: the only path from a draft to a real write."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.confirm import is_affirmative
from app.tools.pending import EXECUTORS, latest_draft
from app.tools.registry import ToolContext, tool


class ActionIn(BaseModel):
    pending_action_id: int | None = Field(None, description="Id from the read-back. Omit for the latest draft.")


@tool("confirm_action",
      "Commit a drafted action AFTER you read it back and the employee clearly said yes (haan / ho / yes).",
      ActionIn, "high")
async def confirm_action(ctx: ToolContext, db: AsyncSession, args: ActionIn) -> dict:
    pa = await latest_draft(ctx, db, args.pending_action_id, lock=True)
    if not pa:
        return {"ok": False, "status": "blocked", "error": "There is no drafted action to confirm."}
    if pa.status != "draft":
        return {"ok": pa.status == "committed", "status": "blocked",
                "error": f"Action {pa.id} is already {pa.status}.", "result": pa.result}

    if pa.created_turn >= await ctx.state.turn():
        return {"ok": False, "status": "blocked", "reason": "not_read_back",
                "error": "Read the summary back to the employee and wait for their answer first.",
                "read_back": pa.summary}
    heard = ctx.user_utterance()
    if get_settings().strict_confirm and not is_affirmative(heard):
        return {"ok": False, "status": "blocked", "reason": "no_spoken_yes",
                "error": f"The employee's last words ('{heard}') were not a clear yes. "
                         "Ask them to confirm again, or cancel.",
                "read_back": pa.summary}

    result = await EXECUTORS[pa.kind](ctx, db, pa.payload)
    if result.get("ok"):
        pa.status, pa.result, pa.resolved_at = "committed", result, datetime.now(UTC)
    if ctx.emit:
        await ctx.emit({"type": "pending_action", "id": pa.id, "kind": pa.kind,
                        "summary": pa.summary, "risk": pa.risk, "status": pa.status, "result": result})
    return result


@tool("cancel_action", "Cancel a drafted action when the employee says no or changes their mind.",
      ActionIn, "low")
async def cancel_action(ctx: ToolContext, db: AsyncSession, args: ActionIn) -> dict:
    pa = await latest_draft(ctx, db, args.pending_action_id, lock=True)
    if not pa or pa.status != "draft":
        return {"ok": False, "status": "not_found", "error": "No drafted action to cancel."}
    pa.status, pa.resolved_at = "cancelled", datetime.now(UTC)
    if ctx.emit:
        await ctx.emit({"type": "pending_action", "id": pa.id, "kind": pa.kind,
                        "summary": pa.summary, "risk": pa.risk, "status": "cancelled"})
    return {"ok": True, "status": "cancelled", "message": f"Cancelled: {pa.summary}"}
