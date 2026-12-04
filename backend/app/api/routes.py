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
                        Membership, PendingAction, Product, Purchase, SalesOrder, Shipment, ShipmentItem)
from app.pnl import period_start, profit_and_loss, signed_total, stock_value
from app.auth import User, current_user, login_with_pin, manager_only, requires
from app.config import get_settings
from app.rules.engine import outstanding, payable
from app.tools.inventory import product_brief
from app.tools.shipment import shipment_brief

# Every route here needs a signed-in user. Health and sign-in are on the open router.
router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
open_router = APIRouter(prefix="/api")
Manager = Annotated[User, Depends(manager_only)]
Me = Annotated[User, Depends(current_user)]
SeeMoney = Annotated[User, Depends(requires("see_money"))]
SeeCosts = Annotated[User, Depends(requires("see_costs"))]


@open_router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.get("/employees")
async def employees(me: Manager) -> list[dict]:
    """People in this store (names for the desk's feeds)."""
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Membership).where(Membership.store_id == me.store_id)
                                 .order_by(Membership.employee_id))).all()
        return [{"id": m.employee_id, "name": m.employee.name, "position": m.position.name,
                 "language": m.employee.preferred_language, "status": m.status} for m in rows]


@router.get("/inventory")
async def inventory(me: Me) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Inventory).order_by(Inventory.product_id))).all()
        out = []
        for r in rows:
            row = {**product_brief(r.product), "location": r.location, "on_hand": r.on_hand,
                   "reserved": r.reserved, "available": r.on_hand - r.reserved}
            if me.can("see_costs"):  # costs and margins only for positions that may see them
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
async def get_approvals(me: Manager, status: str = "pending") -> list[dict]:
    return await approvals.list_approvals(None if status == "all" else status, viewer=me)


class DecisionIn(BaseModel):
    approve: bool


@router.post("/approvals/{approval_id}/decision")
async def decide(approval_id: int, body: DecisionIn, user: Manager) -> dict:
    try:  # the approver is whoever is signed in, never an id from the request
        return await approvals.decide(approval_id, user, body.approve)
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
async def balances(_: SeeMoney) -> list[dict]:
    async with SessionLocal() as db:
        parties = (await db.scalars(select(LedgerEntry.party).where(LedgerEntry.type == "sale").distinct())).all()
        out = [{"party": p, "outstanding": str(due)} for p in parties if (due := await outstanding(db, p)) != 0]
    return sorted(out, key=lambda r: -float(r["outstanding"]))


@router.get("/events")
async def stream(request: Request, me: Manager) -> StreamingResponse:
    q = events.subscribe(me.store_id)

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
async def pnl(_: SeeCosts, period: str = "today") -> dict:
    if period not in ("today", "week", "month", "30d"):
        raise HTTPException(400, "period is today, week, month or 30d")
    async with SessionLocal() as db:
        return await profit_and_loss(db, period)


@router.get("/purchases")
async def purchases(_: SeeCosts, limit: int = 20, sku: str | None = None) -> list[dict]:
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
async def payables(_: SeeMoney) -> list[dict]:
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
    store_code: str = ""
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
    """Floor-phone sign-in: store code + login ID + PIN."""
    if get_settings().auth_mode not in ("simple", "both"):
        raise HTTPException(400, "Sign in with Firebase on this server.")
    member, token = await login_with_pin(body.store_code, body.login_id, body.pin)
    return {"token": token, "store_id": member.store_id, "user": member_json(member)}


def member_json(m: User) -> dict:
    return {"id": m.employee_id, "name": m.name, "role": m.role, "desk": m.is_manager, "store_id": m.store_id,
            "store_name": m.store_name, "position": m.position, "is_owner": m.is_owner,
            "permissions": sorted(m.permissions | ({"*"} if m.is_owner else set())),
            "limits": {k: str(v) for k, v in m.limits.items()}, "language": m.language}


@open_router.get("/auth/me")
async def me(user: Me) -> dict:
    return member_json(user)


# ---------------------------------------------------------------- screen text in Hindi / Marathi

class TranslateIn(BaseModel):
    lang: str = Field(pattern="^(hi|mr)$")
    texts: list[Annotated[str, Field(max_length=600)]] = Field(max_length=120)


# Signed-out pages (sign-in, join) may add a little new text per address per hour; signed-in
# people may add any. Text already translated is always free.
_ANON_BUDGET = 6000
_anon_spent: dict[str, tuple[float, int]] = {}


@open_router.post("/translate")
async def translate_screen(body: TranslateIn, request: Request,
                           authorization: str | None = Header(None)) -> dict:
    from app import translate
    from app.auth import person_from_token

    signed_in = False
    if authorization and authorization.lower().startswith("bearer "):
        try:
            signed_in = (await person_from_token(authorization[7:])) is not None
        except HTTPException:
            signed_in = False
    texts = [t.strip() for t in body.texts]
    allow_new = True
    if not signed_in:
        ip = request.client.host if request.client else "?"
        start, used = _anon_spent.get(ip, (0.0, 0))
        now = datetime.now(UTC).timestamp()
        if now - start > 3600:
            start, used = now, 0
        new_chars = sum(len(t) for t in texts)
        allow_new = used + new_chars <= _ANON_BUDGET
        _anon_spent[ip] = (start, used + (new_chars if allow_new else 0))
    out = await translate.translate(texts, body.lang, allow_new=allow_new)
    return {"lang": body.lang, "translations": out}
