"""Read APIs for the floor screen (and the Day 2 dashboard)."""

from fastapi import APIRouter
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Employee, Inventory, PendingAction, SalesOrder, Shipment
from app.tools.inventory import product_brief
from app.tools.shipment import shipment_brief

router = APIRouter(prefix="/api")


@router.get("/health")
async def health() -> dict:
    return {"ok": True}


@router.get("/employees")
async def employees() -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Employee).order_by(Employee.id))).all()
        return [{"id": e.id, "name": e.name, "role": e.role, "language": e.preferred_language} for e in rows]


@router.get("/inventory")
async def inventory() -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Inventory).order_by(Inventory.product_id))).all()
        return [{**product_brief(r.product), "location": r.location, "on_hand": r.on_hand,
                 "reserved": r.reserved, "available": r.on_hand - r.reserved} for r in rows]


@router.get("/orders")
async def orders() -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(SalesOrder).order_by(SalesOrder.order_ref))).all()
        return [{"order_ref": o.order_ref, "customer": o.customer, "destination": o.destination,
                 "status": o.status,
                 "lines": [{**product_brief(l.product), "quantity": l.quantity} for l in o.lines]}
                for o in rows]


@router.get("/shipments")
async def shipments(limit: int = 20) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Shipment).order_by(Shipment.id.desc()).limit(limit))).all()
        return [{**shipment_brief(s), "created_at": s.created_at} for s in rows]


@router.get("/pending-actions")
async def pending_actions(limit: int = 20) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(PendingAction).order_by(PendingAction.id.desc()).limit(limit))).all()
        return [{"id": p.id, "kind": p.kind, "summary": p.summary, "status": p.status,
                 "risk": p.risk, "created_at": p.created_at} for p in rows]
