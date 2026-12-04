"""APIs for the floor screen and the manager dashboard."""

import asyncio
import json
from datetime import UTC, datetime

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import approvals, bills, events, knowledge
from app.analytics import analytics
from app.db import SessionLocal
from app.models import (ApprovalTask, Attachment, AuditEvent, Delivery, Document, Employee, Inventory, LedgerEntry,
                        PendingAction, Product, Purchase, SalesOrder, Shipment, ShipmentItem)
from app.pnl import period_start, profit_and_loss, signed_total, stock_value
from app.auth import User, current_user, employee_for, firebase_identity, login_with_pin, manager_only
from app.config import get_settings
from app.rules.engine import outstanding, payable
from app.tools.inventory import product_brief
from app.tools.shipment import shipment_brief

# Every route here needs a signed-in user. Health and sign-in are on the open router.
router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
open_router = APIRouter(prefix="/api")
Manager = Annotated[User, Depends(manager_only)]
Me = Annotated[User, Depends(current_user)]


@open_router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.get("/employees")
async def employees(_: Manager) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Employee).order_by(Employee.id))).all()
        return [{"id": e.id, "name": e.name, "role": e.role, "language": e.preferred_language} for e in rows]


@router.get("/inventory")
async def inventory(me: Me) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Inventory).order_by(Inventory.product_id))).all()
        out = []
        for r in rows:
            row = {**product_brief(r.product), "location": r.location, "on_hand": r.on_hand,
                   "reserved": r.reserved, "available": r.on_hand - r.reserved}
            if me.is_manager:  # costs and margins are for managers
                row |= {"avg_cost": str(r.product.avg_cost), "unit_price": str(r.product.unit_price),
                        "value": str(r.product.avg_cost * r.on_hand)}
            out.append(row)
        return out


@router.get("/orders")
async def orders(open_only: bool = False) -> list[dict]:
    async with SessionLocal() as db:
        q = select(SalesOrder).order_by(SalesOrder.order_ref)
        if open_only:
            q = q.where(SalesOrder.status != "fulfilled")
        rows = (await db.scalars(q)).all()
        out = []
        for o in rows:
            shipped = dict((await db.execute(
                select(ShipmentItem.product_id, func.sum(ShipmentItem.quantity)).join(Shipment)
                .where(Shipment.order_ref == o.order_ref, Shipment.status != "cancelled")
                .group_by(ShipmentItem.product_id))).all())
            out.append({"order_ref": o.order_ref, "customer": o.customer, "destination": o.destination,
                        "status": o.status,
                        "lines": [{**product_brief(l.product), "quantity": l.quantity,
                                   "remaining": max(0, l.quantity - int(shipped.get(l.product_id, 0)))}
                                  for l in o.lines]})
        return out


@router.get("/shipments")
async def shipments(user: Me, limit: int = 20, created_by: int | None = None, mine: bool = False) -> list[dict]:
    if mine or not user.is_manager:
        created_by = user.id
    async with SessionLocal() as db:
        q = select(Shipment).order_by(Shipment.id.desc()).limit(limit)
        if created_by:
            q = q.where(Shipment.created_by == created_by)
        rows = (await db.scalars(q)).all()
        deliveries = {d.shipment_id: d for d in (await db.scalars(
            select(Delivery).where(Delivery.shipment_id.in_([s.id for s in rows])).order_by(Delivery.id))).all()}
        return [{**shipment_brief(s), "created_at": s.created_at, "dispatched_at": s.dispatched_at,
                 "delivery": ({"outcome": d.outcome, "remarks": d.remarks, "at": d.created_at}
                              if (d := deliveries.get(s.id)) else None)} for s in rows]


@router.get("/pending-actions")
async def pending_actions(user: Me, limit: int = 20, employee_id: int | None = None, status: str | None = None,
                          mine: bool = False) -> list[dict]:
    if mine or not user.is_manager:
        employee_id = user.id
    async with SessionLocal() as db:
        q = (select(PendingAction, ApprovalTask)
             .outerjoin(ApprovalTask, ApprovalTask.pending_action_id == PendingAction.id)
             .order_by(PendingAction.id.desc()).limit(limit))
        if employee_id:
            q = q.where(PendingAction.employee_id == employee_id)
        if status:
            q = q.where(PendingAction.status.in_(status.split(",")))
        rows = (await db.execute(q)).all()
        return [{"id": p.id, "kind": p.kind, "summary": p.summary, "status": p.status, "risk": p.risk,
                 "employee_id": p.employee_id,
                 "created_at": p.created_at, "resolved_at": p.resolved_at, "result": p.result,
                 "approval": {"id": t.id, "status": t.status, "reason": t.reason} if t else None}
                for p, t in rows]


LOW_STOCK = 20


@router.get("/approvals")
async def get_approvals(_: Manager, status: str = "pending") -> list[dict]:
    return await approvals.list_approvals(None if status == "all" else status)


class DecisionIn(BaseModel):
    approve: bool


@router.post("/approvals/{approval_id}/decision")
async def decide(approval_id: int, body: DecisionIn, user: Manager) -> dict:
    try:  # the approver is whoever is signed in, never an id from the request
        return await approvals.decide(approval_id, user.id, body.approve)
    except approvals.ApprovalError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/activity")
async def activity(_: Manager, limit: int = 40) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
                                 .limit(limit))).all()
        return [{"type": "activity", "id": a.id, "at": a.created_at, "session_id": a.session_id,
                 "employee_id": a.actor_id, "tool": a.tool, "args": a.input, "result": a.result,
                 "status": a.status} for a in rows]


@router.get("/summary")
async def summary(_: Manager) -> dict:
    start = period_start("today")
    async with SessionLocal() as db:
        dispatched = await db.scalar(select(func.count()).select_from(Shipment).where(
            Shipment.dispatched_at >= start)) or 0
        sales = await db.scalar(select(func.sum(LedgerEntry.amount)).where(
            LedgerEntry.type == "sale", LedgerEntry.shipment_id.is_not(None), LedgerEntry.created_at >= start)) or 0
        collected = await signed_total(db, "payment", start, positive="credit")
        blocked = await db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.status == "blocked", AuditEvent.created_at >= start)) or 0
        pending = await db.scalar(select(func.count()).select_from(ApprovalTask).where(
            ApprovalTask.status == "pending")) or 0
        low = await db.scalar(select(func.count()).select_from(Inventory).where(
            Inventory.on_hand - Inventory.reserved < LOW_STOCK)) or 0
        worth = await stock_value(db)
    return {"dispatched_today": dispatched, "dispatched_value": str(sales), "collected_today": str(collected),
            "blocked_today": blocked, "pending_approvals": pending, "low_stock_items": low,
            "stock_value": str(worth)}


@router.get("/balances")
async def balances() -> list[dict]:
    async with SessionLocal() as db:
        parties = (await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "sale").distinct())).all()
        out = [{"party": p, "outstanding": str(due)} for p in parties if (due := await outstanding(db, p)) != 0]
    return sorted(out, key=lambda r: -float(r["outstanding"]))


@router.get("/events")
async def stream(request: Request, _: Manager) -> StreamingResponse:
    q = events.subscribe()

    async def gen():
        try:
            yield "retry: 2000\n\n"
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            events.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- purchases, P&L, bills

@router.get("/pnl")
async def pnl(_: Manager, period: str = "today") -> dict:
    if period not in ("today", "week", "month", "30d"):
        raise HTTPException(400, "period is today, week, month or 30d")
    async with SessionLocal() as db:
        return await profit_and_loss(db, period)


@router.get("/purchases")
async def purchases(limit: int = 20, sku: str | None = None) -> list[dict]:
    async with SessionLocal() as db:
        q = select(Purchase).join(Product).order_by(Purchase.created_at.desc(), Purchase.id.desc()).limit(limit)
        if sku:
            q = q.where(Product.sku == sku)
        rows = (await db.scalars(q)).all()
        out = []
        for p in rows:
            prev = await db.scalar(select(Purchase.unit_cost).where(
                Purchase.product_id == p.product_id, Purchase.created_at < p.created_at)
                .order_by(Purchase.created_at.desc()).limit(1))
            out.append({"id": p.id, "product": p.product.name, "sku": p.product.sku, "unit": p.product.unit,
                        "quantity": p.quantity, "unit_cost": str(p.unit_cost), "total_cost": str(p.total_cost),
                        "supplier": p.supplier, "bill_ref": p.bill_ref, "created_at": p.created_at,
                        "bill_url": f"/api/uploads/{p.attachment_id}" if p.attachment_id else None,
                        "previous_cost": str(prev) if prev is not None else None,
                        "change_pct": round(float((p.unit_cost - prev) / prev * 100), 1) if prev else None})
        return out


@router.get("/payables")
async def payables() -> list[dict]:
    async with SessionLocal() as db:
        names = (await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "purchase").distinct())).all()
        out = [{"supplier": n, "we_owe": str(await payable(db, n))} for n in names]
    return sorted(out, key=lambda r: -float(r["we_owe"]))


@router.post("/uploads")
async def upload(file: UploadFile, user: Me) -> dict:
    try:
        a = await bills.save_upload(await file.read(), file.content_type or "", user.id)
    except bills.BillError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": a.id, "url": f"/api/uploads/{a.id}", "mime": a.mime, "size": a.size}


@router.get("/uploads/{attachment_id}")
async def get_upload(attachment_id: int) -> FileResponse:
    async with SessionLocal() as db:
        a = await db.get(Attachment, attachment_id)
    if not a:
        raise HTTPException(404, "Not found")
    return FileResponse(bills.attachment_file(a), media_type=a.mime)


class ScanIn(BaseModel):
    attachment_id: int


@router.post("/bills/scan")
async def scan_bill(body: ScanIn) -> dict:
    try:
        return await bills.scan_attachment(body.attachment_id)
    except bills.BillError as e:
        raise HTTPException(400, str(e)) from e


# ---------------------------------------------------------------- SOP documents

@router.get("/sops")
async def list_sops() -> list[dict]:
    async with SessionLocal() as db:
        docs = (await db.scalars(select(Document).order_by(Document.title))).all()
        return [{"slug": d.slug, "title": d.title, "filename": d.filename, "passages": d.chunks,
                 "added": d.created_at} for d in docs]


@router.post("/sops")
async def upload_sop(file: UploadFile, user: Manager) -> dict:
    data = await file.read()
    name = file.filename or "document.txt"
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "That document is over 5 MB.")
    if name.lower().endswith(".pdf"):
        text = knowledge.pdf_text(data)
    elif name.lower().endswith((".md", ".txt")):
        text = data.decode("utf-8", errors="replace")
    else:
        raise HTTPException(400, "Upload a PDF, .md or .txt file.")
    try:
        async with SessionLocal() as db, db.begin():
            doc = await knowledge.ingest(db, text=text, filename=name, uploaded_by=user.id)
            return {"slug": doc.slug, "title": doc.title, "passages": doc.chunks}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/analytics")
async def get_analytics(_: Manager, days: int = 14) -> dict:
    async with SessionLocal() as db:
        return await analytics(db, max(1, min(days, 90)))


# ---------------------------------------------------------------- sign-in

class LoginIn(BaseModel):
    login_id: str
    pin: str


@open_router.get("/auth/config")
async def auth_config() -> dict:
    s = get_settings()
    out: dict = {"mode": s.auth_mode}
    if s.auth_mode in ("firebase", "both"):
        out["firebase"] = {"apiKey": s.firebase_api_key, "authDomain": s.firebase_auth_domain,
                           "projectId": s.firebase_project_id, "appId": s.firebase_app_id}
    return out


@open_router.post("/auth/login")
async def login(body: LoginIn) -> dict:
    if get_settings().auth_mode not in ("simple", "both"):
        raise HTTPException(400, "Sign in with Firebase on this server.")
    user, token = await login_with_pin(body.login_id, body.pin)
    return {"token": token, "user": {"id": user.id, "name": user.name, "role": user.role}}


@open_router.get("/auth/me")
async def me(user: Me) -> dict:
    return {"id": user.id, "name": user.name, "role": user.role}


# ---------------------------------------------------------------- Firebase sign-up

LANGUAGES = ("hinglish", "hindi", "marathi", "english")


def _firebase_on() -> None:
    if get_settings().auth_mode not in ("firebase", "both"):
        raise HTTPException(400, "Firebase sign-in is off on this server.")


def _bearer(authorization: str | None) -> str | None:
    return authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None


@open_router.get("/auth/account")
async def firebase_account(authorization: str | None = Header(None)) -> dict:
    """Where a Firebase sign-in stands: no KaamAI account yet, waiting, rejected or active."""
    _firebase_on()
    who = await firebase_identity(_bearer(authorization))
    async with SessionLocal() as db, db.begin():
        e = await employee_for(who, db)
        if e is None:
            return {"state": "none", "email": who.email, "name": who.name}
        state = e.signup_status or ("active" if e.active else "disabled")
        return {"state": state, "email": who.email, "name": e.name}


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    language: str = "hinglish"


@open_router.post("/auth/signup")
async def firebase_signup(body: SignupIn, authorization: str | None = Header(None)) -> dict:
    """A new floor worker asks to join. The account waits until a manager approves it."""
    _firebase_on()
    who = await firebase_identity(_bearer(authorization))
    if not who.email:
        raise HTTPException(400, "This sign-in has no email address. Use email or Google.")
    lang = body.language if body.language in LANGUAGES else "hinglish"
    async with SessionLocal() as db, db.begin():
        e = await employee_for(who, db)
        if e is not None:
            if e.signup_status == "rejected":
                raise HTTPException(403, "A manager turned down this sign-up. Ask them to add you.")
            return {"state": e.signup_status or "active"}
        e = Employee(name=body.name.strip(), role="employee", preferred_language=lang, email=who.email,
                     firebase_uid=who.uid, active=False, signup_status="pending",
                     signed_up_at=datetime.now(UTC), permissions=[])
        db.add(e)
        await db.flush()
        new = {"id": e.id, "name": e.name, "email": e.email, "language": lang}
    events.publish({"type": "signup", "employee": new})
    return {"state": "pending"}


@router.get("/signups")
async def signups(_: Manager) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Employee).where(Employee.signup_status == "pending")
                                 .order_by(Employee.signed_up_at))).all()
        return [{"id": e.id, "name": e.name, "email": e.email, "language": e.preferred_language,
                 "at": e.signed_up_at} for e in rows]


class SignupDecisionIn(BaseModel):
    approve: bool
    role: str = "employee"


@router.post("/signups/{employee_id}")
async def decide_signup(employee_id: int, body: SignupDecisionIn, user: Manager) -> dict:
    if body.role not in ("employee", "manager"):
        raise HTTPException(400, "Role must be employee or manager.")
    async with SessionLocal() as db, db.begin():
        e = await db.get(Employee, employee_id)
        if e is None or e.signup_status != "pending":
            raise HTTPException(404, "No sign-up is waiting with that id.")
        e.signup_status = None if body.approve else "rejected"
        e.active = body.approve
        if body.approve:
            e.role = body.role
            e.permissions = ["approve", "undo"] if body.role == "manager" else []
        db.add(AuditEvent(session_id="desk", actor_id=user.id, tool="decide_signup",
                          input={"employee_id": employee_id, "approve": body.approve, "role": body.role},
                          result={"name": e.name, "email": e.email}, status="ok"))
    events.publish({"type": "signup_decided", "employee_id": employee_id, "approved": body.approve})
    return {"ok": True, "approved": body.approve}
