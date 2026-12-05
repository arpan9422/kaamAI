"""Manager decisions on actions that were over policy. Approving runs the same
executor the employee's confirm would have, re-checking the rules (stock may
have moved), and tells the employee by voice if they are still connected."""

from datetime import UTC, datetime

from sqlalchemy import select

from app import events
from app.db import SessionLocal
from app.models import ApprovalTask, AuditEvent, Employee, PendingAction
from app.auth import load_member
from app.permissions import Member
from app.rules.engine import action_value, evaluate, is_approver
from app.session_state import SessionState
from app.tools.pending import EXECUTORS, emit_action
from app.tools.registry import ToolContext


class ApprovalError(Exception):
    pass


async def list_approvals(status: str | None = "pending", limit: int = 30, viewer: Member | None = None) -> list[dict]:
    """Approval requests in this store. With a viewer, each says whether they may decide it."""
    async with SessionLocal() as db:
        q = (select(ApprovalTask, PendingAction, Employee)
             .join(PendingAction, PendingAction.id == ApprovalTask.pending_action_id)
             .outerjoin(Employee, Employee.id == PendingAction.employee_id)
             .order_by(ApprovalTask.id.desc()).limit(limit))
        if status:
            q = q.where(ApprovalTask.status == status)
        rows = (await db.execute(q)).all()
        return [{"id": t.id, "status": t.status, "reason": t.reason, "created_at": t.created_at,
                 "decided_at": t.decided_at, "kind": pa.kind, "summary": pa.summary,
                 "requested_by": e.name if e else None, "result": pa.result,
                 "value": str(action_value(pa.kind, pa.payload or {})),
                 "can_decide": viewer is None or is_approver(viewer, action_value(pa.kind, pa.payload or {}))}
                for t, pa, e in rows]


async def decide(approval_id: int, approver: Member, approve: bool) -> dict:
    live = None
    async with SessionLocal() as db, db.begin():
        task = await db.get(ApprovalTask, approval_id, with_for_update=True)
        if not task:
            raise ApprovalError("No such approval request.")
        if task.status != "pending":
            raise ApprovalError(f"This request was already {task.status}.")
        pa = await db.get(PendingAction, task.pending_action_id, with_for_update=True)
        if not is_approver(approver, action_value(pa.kind, pa.payload or {})):
            raise ApprovalError(f"A {approver.position} can't decide this one; it is above their approval limit."
                                if approver.can("approve") else f"A {approver.position} can't approve requests.")
        requester = await load_member(db, pa.employee_id)

        live = await events.find_session(pa.session_id)
        ctx = ToolContext(session_id=pa.session_id, employee_id=pa.employee_id,
                          state=SessionState(pa.session_id), emit=live.emit if live else None)
        now = datetime.now(UTC)
        task.approver_id, task.decided_at = approver.employee_id, now

        if approve:
            decision = await evaluate(db, pa.kind, pa.payload, requester, approved=True)
            savepoint = await db.begin_nested()
            result = decision.as_result() if decision.outcome == "block" else \
                await EXECUTORS[pa.kind](ctx, db, pa.payload)
            if result.get("ok"):
                await savepoint.commit()
                task.status, pa.status = "approved", "committed"
            else:
                await savepoint.rollback()
                task.status, pa.status = "failed", "blocked"
        else:
            result = {"ok": True, "status": "rejected"}
            task.status, pa.status = "rejected", "cancelled"
        pa.result, pa.resolved_at = result, now
        audit = AuditEvent(session_id=pa.session_id, actor_id=approver.employee_id,
                           tool="approve_action" if approve else "reject_action",
                           input={"approval_id": task.id, "pending_action_id": pa.id},
                           result=result, status="ok" if result.get("ok") else "blocked")
        db.add(audit)
        await db.flush()
        activity = {"type": "activity", "id": audit.id, "at": audit.created_at, "session_id": pa.session_id,
                    "employee_id": approver.employee_id, "tool": audit.tool, "args": audit.input, "result": result,
                    "status": audit.status}
        summary, status, kind = pa.summary, task.status, pa.kind
        await emit_action(ctx, pa, result=result, approval_id=task.id, approver=approver.name)
        approver_name = approver.name

    events.publish(activity)
    events.publish({"type": "approval", "id": approval_id, "status": status, "summary": summary,
                    "approver": approver_name, "result": result})
    if live:
        what = {"approved": f"approved and done: {result.get('message', summary)}",
                "rejected": f"rejected: {summary}",
                "failed": f"approved, but it could not be done: {result.get('error', '')}"}[status]
        await live.say(f"(System update, not from the employee: manager {approver_name.split()[0]} {what} "
                       "Tell the employee in one short sentence in their language.)")
    return {"id": approval_id, "status": status, "kind": kind, "result": result}
