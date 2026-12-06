"""Stores and the people in them: start a store, join one (code / QR / invite link),
manage the team and its positions, store settings.

Who may do what:
  * anyone signed in (Firebase)  : start a store, ask to join one, accept an invite
  * manage_team                   : let people in, invite, change positions, take access away, set PINs
  * manage_positions (owner-only) : create and edit positions
  * manage_store (owner-only)     : store details, store-wide limits, join code
Guardrails: a store always keeps an active Owner; only an Owner hands out Owner powers;
nobody changes their own position; every change is in the audit log.
"""

import hashlib
import secrets
import string
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import credits, events
from app.auth import (Person, current_person, current_user, employee_for, firebase_identity, hash_pin,
                      manager_only, requires)
from app.config import get_settings
from app.db import SessionLocal
from app.models import AuditEvent, Document, DocumentChunk, Employee, Inventory, Invite, Membership, Position, \
    Product, Store
from app.permissions import ALL, BUILT_IN, LIMITS, OWNER_ONLY, PERMISSIONS, TEMPLATES, Member, describe
from app.tenancy import store_scope, unscoped

router = APIRouter(prefix="/api")

LANGUAGES = ("hinglish", "hindi", "marathi", "english")
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: read out loud on a dock
INVITE_DAYS = 7

Me = Annotated[Member, Depends(current_user)]
Desk = Annotated[Member, Depends(manager_only)]
TeamAdmin = Annotated[Member, Depends(requires("manage_team"))]
PositionAdmin = Annotated[Member, Depends(requires("manage_positions"))]
StoreAdmin = Annotated[Member, Depends(requires("manage_store"))]
PersonDep = Annotated[Person, Depends(current_person)]


def _bearer(authorization: str | None) -> str | None:
    return authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None


def _firebase_on() -> None:
    if get_settings().auth_mode not in ("firebase", "both"):
        raise HTTPException(400, "Firebase sign-in is off on this server.")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _new_code(db, hint: str) -> str:
    letters = "".join(c for c in hint.upper() if c in CODE_CHARS)[:4] or "KAAM"
    for _ in range(50):
        code = (letters + "".join(secrets.choice(CODE_CHARS) for _ in range(6 - len(letters) + 2)))[:6]
        if not await db.scalar(select(Store.id).where(Store.code == code)):
            return code
    raise HTTPException(500, "Could not make a store code; try again.")


def _audit(db, actor: int, tool: str, data: dict, store_id: int) -> None:
    db.add(AuditEvent(session_id="team", actor_id=actor, tool=tool, input=data, result={}, status="ok",
                      store_id=store_id))


# ---------------------------------------------------------------- the signed-in person

@router.get("/auth/account")
async def account(authorization: str | None = Header(None),
                  user_agent: str | None = Header(None),
                  token: str | None = Query(None, include_in_schema=False)) -> dict:
    """Who is signed in and every store they are part of (any status), for the store picker."""
    from app.auth import person_from_token

    person = await person_from_token(_bearer(authorization) or token, user_agent)
    if person.id is None:
        return {"person": None, "email": person.email, "name": person.name, "stores": []}
    async with SessionLocal() as db:
        e = await db.get(Employee, person.id)
        q = select(Membership).where(Membership.employee_id == person.id).order_by(Membership.id)
        if person.pin_store is not None:
            q = q.where(Membership.store_id == person.pin_store)
        rows = (await db.scalars(q)).all()
    return {"person": {"id": e.id, "name": e.name, "email": e.email, "language": e.preferred_language},
            "email": person.email, "name": e.name, "pin_session": person.pin_store is not None,
            "stores": [{"store_id": m.store_id, "name": m.store.name, "city": m.store.city, "status": m.status,
                        "position": m.position.name, "is_owner": m.position.is_owner} for m in rows]}


class StartStoreIn(BaseModel):
    store_name: str = Field(min_length=2, max_length=160)
    city: str = Field(min_length=2, max_length=80)
    your_name: str = Field(default="", max_length=120)
    language: str = "hinglish"


def _positions_for(store_id: int) -> list[Position]:
    return [Position(store_id=store_id, name=n, permissions=list(p["permissions"]), limits=dict(p["limits"]),
                     is_owner=p.get("is_owner", False), built_in=True) for n, p in BUILT_IN.items()]


@router.post("/stores")
async def start_store(body: StartStoreIn, authorization: str | None = Header(None)) -> dict:
    """A new owner starts their store: built-in positions, them as Owner, default SOPs."""
    _firebase_on()
    who = await firebase_identity(_bearer(authorization))
    lang = body.language if body.language in LANGUAGES else "hinglish"
    async with SessionLocal() as db, db.begin():
        person = await employee_for(who, db, create=True, name=body.your_name, language=lang)
        if body.your_name.strip():
            person.name = body.your_name.strip()
        store = Store(code=await _new_code(db, body.city), name=body.store_name.strip(), city=body.city.strip(),
                      settings={}, created_by=person.id)
        db.add(store)
        await db.flush()
        positions = _positions_for(store.id)
        db.add_all(positions)
        await db.flush()
        owner = next(p for p in positions if p.is_owner)
        db.add(Membership(employee_id=person.id, store_id=store.id, position_id=owner.id, status="active",
                          joined_at=datetime.now(UTC)))
        _audit(db, person.id, "start_store", {"name": store.name, "city": store.city}, store.id)
        store_id, code = store.id, store.code
    await credits.start_trial(store_id)
    await _copy_default_sops(store_id)
    return {"store_id": store_id, "code": code}


async def _copy_default_sops(store_id: int) -> None:
    """New stores start with the standard SOPs (copied, embeddings included, from the first
    store that has them), so "what's the process for damaged goods?" works on day one."""
    with unscoped():
        async with SessionLocal() as db, db.begin():
            source = await db.scalar(select(Document.store_id).where(Document.store_id != store_id)
                                     .order_by(Document.store_id).limit(1))
            if source is None:
                return
            docs = (await db.scalars(select(Document).where(Document.store_id == source))).all()
            chunks = (await db.scalars(select(DocumentChunk).where(DocumentChunk.store_id == source))).all()
            db.add_all(Document(store_id=store_id, slug=d.slug, title=d.title, filename=d.filename, chunks=d.chunks)
                       for d in docs)
            db.add_all(DocumentChunk(store_id=store_id, doc_id=c.doc_id, source=c.source, section=c.section,
                                     text=c.text, embedding=c.embedding) for c in chunks)


# ---------------------------------------------------------------- joining by code / QR

async def _store_by_code(db, code: str) -> Store:
    store = await db.scalar(select(Store).where(func.upper(Store.code) == code.strip().upper()))
    if store is None:
        raise HTTPException(404, "No store has that code. Check it with your manager.")
    return store


@router.get("/join/{code}")
async def join_info(code: str) -> dict:
    """Public: which store a code belongs to, so the join page can say its name."""
    async with SessionLocal() as db:
        s = await _store_by_code(db, code)
        return {"id": s.id, "name": s.name, "city": s.city, "code": s.code}


class JoinIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    language: str = "hinglish"


@router.post("/join/{code}")
async def join(code: str, body: JoinIn, authorization: str | None = Header(None)) -> dict:
    """Ask to join a store. The request waits until someone who manages the team lets you in."""
    _firebase_on()
    who = await firebase_identity(_bearer(authorization))
    lang = body.language if body.language in LANGUAGES else "hinglish"
    async with SessionLocal() as db, db.begin():
        store = await _store_by_code(db, code)
        person = await employee_for(who, db, create=True, name=body.name, language=lang)
        person.preferred_language = lang
        m = await db.scalar(select(Membership).where(Membership.employee_id == person.id,
                                                     Membership.store_id == store.id))
        if m is not None:
            if m.status in ("revoked", "rejected"):
                raise HTTPException(403, "Your access to this store was removed. Ask the owner to invite you.")
            return {"store_id": store.id, "status": m.status}
        floor = await db.scalar(select(Position).where(Position.store_id == store.id, Position.name == "Floor worker"))
        if floor is None:
            floor = await db.scalar(select(Position).where(Position.store_id == store.id, Position.is_owner.is_(False))
                                    .order_by(Position.id))
        m = Membership(employee_id=person.id, store_id=store.id, position_id=floor.id, status="pending")
        db.add(m)
        await db.flush()
        new = {"membership_id": m.id, "name": person.name, "email": person.email, "language": lang}
        store_id = store.id
    events.publish({"type": "team", "what": "join_request", **new}, store_id=store_id)
    return {"store_id": store_id, "status": "pending"}


# ---------------------------------------------------------------- invite links

class InviteIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    contact: str = Field(default="", max_length=200)
    position_id: int


@router.post("/invites")
async def create_invite(body: InviteIn, me: TeamAdmin) -> dict:
    async with SessionLocal() as db, db.begin():
        pos = await _position(db, me, body.position_id)
        _check_grant(me, pos)
        token = secrets.token_urlsafe(24)
        inv = Invite(store_id=me.store_id, token_hash=_hash(token), name=body.name.strip(),
                     contact=body.contact.strip() or None, position_id=pos.id, created_by=me.employee_id,
                     expires_at=datetime.now(UTC) + timedelta(days=INVITE_DAYS))
        db.add(inv)
        _audit(db, me.employee_id, "invite", {"name": inv.name, "position": pos.name}, me.store_id)
        await db.flush()
        return {"id": inv.id, "token": token, "path": f"/invite/{token}", "expires_at": inv.expires_at,
                "position": pos.name, "name": inv.name}


@router.get("/invites")
async def list_invites(me: TeamAdmin) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.execute(select(Invite, Position).join(Position, Position.id == Invite.position_id)
                                 .where(Invite.store_id == me.store_id, Invite.used_at.is_(None),
                                        Invite.expires_at > datetime.now(UTC)).order_by(Invite.id.desc()))).all()
        return [{"id": i.id, "name": i.name, "contact": i.contact, "position": p.name, "expires_at": i.expires_at}
                for i, p in rows]


@router.delete("/invites/{invite_id}")
async def cancel_invite(invite_id: int, me: TeamAdmin) -> dict:
    async with SessionLocal() as db, db.begin():
        inv = await db.get(Invite, invite_id)
        if inv is None or inv.store_id != me.store_id:
            raise HTTPException(404, "No such invite.")
        inv.expires_at = datetime.now(UTC)
    return {"ok": True}


async def _invite_by_token(db, token: str) -> tuple[Invite, Store, Position]:
    inv = await db.scalar(select(Invite).where(Invite.token_hash == _hash(token)))
    if inv is None or inv.used_at is not None or inv.expires_at <= datetime.now(UTC):
        raise HTTPException(404, "This invite link has been used or has expired. Ask for a new one.")
    return inv, await db.get(Store, inv.store_id), await db.get(Position, inv.position_id)


@router.get("/invites/open/{token}")
async def invite_info(token: str) -> dict:
    """Public: what an invite link is for, so the page can greet the person."""
    async with SessionLocal() as db:
        inv, store, pos = await _invite_by_token(db, token)
        return {"store_name": store.name, "city": store.city, "name": inv.name, "position": pos.name}


class AcceptIn(BaseModel):
    language: str = "hinglish"


@router.post("/invites/open/{token}")
async def accept_invite(token: str, body: AcceptIn, authorization: str | None = Header(None)) -> dict:
    """Join through an invite: straight in, with the position the inviter chose."""
    _firebase_on()
    who = await firebase_identity(_bearer(authorization))
    async with SessionLocal() as db, db.begin():
        inv, store, pos = await _invite_by_token(db, token)
        await db.refresh(inv, with_for_update=True)
        if inv.used_at is not None:
            raise HTTPException(404, "This invite link has been used. Ask for a new one.")
        lang = body.language if body.language in LANGUAGES else "hinglish"
        person = await employee_for(who, db, create=True, name=inv.name, language=lang)
        now = datetime.now(UTC)
        m = await db.scalar(select(Membership).where(Membership.employee_id == person.id,
                                                     Membership.store_id == store.id))
        if m is None:
            m = Membership(employee_id=person.id, store_id=store.id, position_id=pos.id)
            db.add(m)
        elif m.status == "active" and m.position.is_owner:
            pass  # an owner opening their own link keeps Owner
        else:
            m.position_id = pos.id
        m.status, m.joined_at, m.invited_by, m.revoked_at = "active", now, inv.created_by, None
        inv.used_at, inv.used_by = now, person.id
        _audit(db, person.id, "accept_invite", {"position": pos.name}, store.id)
        store_id = store.id
    events.publish({"type": "team", "what": "joined", "name": person.name}, store_id=store_id)
    return {"store_id": store_id, "status": "active"}


# ---------------------------------------------------------------- the team

async def _position(db, me: Member, position_id: int) -> Position:
    pos = await db.get(Position, position_id)
    if pos is None or pos.store_id != me.store_id:
        raise HTTPException(404, "No such position in this store.")
    return pos


def _check_grant(me: Member, pos: Position) -> None:
    """Only an owner can make owners or hand out owner-only powers."""
    if not me.is_owner and (pos.is_owner or set(pos.permissions or []) & OWNER_ONLY):
        raise HTTPException(403, f"Only an owner can give someone the {pos.name} position.")


@router.get("/team")
async def team(me: TeamAdmin) -> list[dict]:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Membership).where(Membership.store_id == me.store_id)
                                 .order_by(Membership.status != "pending", Membership.id))).all()
        return [{"membership_id": m.id, "employee_id": m.employee_id, "name": m.employee.name,
                 "email": m.employee.email, "language": m.employee.preferred_language, "status": m.status,
                 "position_id": m.position_id, "position": m.position.name, "is_owner": m.position.is_owner,
                 "login_id": m.login_id, "has_pin": bool(m.pin_hash), "requested_at": m.requested_at,
                 "joined_at": m.joined_at, "last_seen_at": m.last_seen_at, "is_me": m.employee_id == me.employee_id}
                for m in rows]


class TeamActionIn(BaseModel):
    action: Literal["approve", "reject", "revoke", "restore", "set_position"]
    position_id: int | None = None


async def _active_owners(db, store_id: int) -> int:
    return await db.scalar(select(func.count()).select_from(Membership).join(Position)
                           .where(Membership.store_id == store_id, Membership.status == "active",
                                  Position.is_owner.is_(True))) or 0


@router.post("/team/{membership_id}")
async def team_action(membership_id: int, body: TeamActionIn, me: TeamAdmin) -> dict:
    async with SessionLocal() as db, db.begin():
        m = await db.scalar(select(Membership).where(Membership.id == membership_id).with_for_update(of=Membership))
        if m is None or m.store_id != me.store_id:
            raise HTTPException(404, "That person is not in this store.")
        if m.employee_id == me.employee_id:
            raise HTTPException(403, "You can't change your own access. Ask another manager or the owner.")
        if m.position.is_owner and not me.is_owner:
            raise HTTPException(403, "Only an owner can change another owner.")
        now = datetime.now(UTC)
        new_pos = await _position(db, me, body.position_id) if body.position_id else None
        if new_pos:
            _check_grant(me, new_pos)

        if body.action in ("approve", "restore"):
            if body.action == "approve" and m.status != "pending":
                raise HTTPException(409, "This request was already handled.")
            if body.action == "restore" and m.status not in ("revoked", "rejected"):
                raise HTTPException(409, "This person already has access.")
            m.status, m.joined_at, m.decided_by, m.revoked_at = "active", m.joined_at or now, me.employee_id, None
            if new_pos:
                m.position_id = new_pos.id
        elif body.action in ("reject", "revoke"):
            if body.action == "reject" and m.status != "pending":
                raise HTTPException(409, "This request was already handled.")
            if m.position.is_owner and m.status == "active" and await _active_owners(db, me.store_id) <= 1:
                raise HTTPException(409, "A store needs at least one owner.")
            m.status = "rejected" if body.action == "reject" else "revoked"
            m.revoked_at, m.revoked_by, m.decided_by = now, me.employee_id, me.employee_id
        else:  # set_position
            if new_pos is None:
                raise HTTPException(400, "Choose a position.")
            if m.position.is_owner and not new_pos.is_owner and await _active_owners(db, me.store_id) <= 1:
                raise HTTPException(409, "A store needs at least one owner. Make someone else owner first.")
            m.position_id = new_pos.id
        _audit(db, me.employee_id, f"team_{body.action}",
               {"membership_id": m.id, "name": m.employee.name, "position": new_pos.name if new_pos else None},
               me.store_id)
        employee_id, name, status = m.employee_id, m.employee.name, m.status
    if status in ("revoked", "rejected"):
        await events.end_sessions_of(employee_id, me.store_id, "Your access to this store was removed.")
    events.publish({"type": "team", "what": body.action, "name": name}, store_id=me.store_id)
    return {"ok": True, "status": status}


class PinIn(BaseModel):
    login_id: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")
    pin: str = Field(pattern=r"^\d{4,6}$")


@router.post("/team/{membership_id}/pin")
async def set_pin(membership_id: int, body: PinIn, me: TeamAdmin) -> dict:
    """Floor-phone sign-in for this person in this store (store code + login ID + PIN)."""
    async with SessionLocal() as db, db.begin():
        m = await db.get(Membership, membership_id)
        if m is None or m.store_id != me.store_id:
            raise HTTPException(404, "That person is not in this store.")
        if m.position.is_owner and m.employee_id != me.employee_id and not me.is_owner:
            raise HTTPException(403, "Only an owner can set another owner's PIN.")
        taken = await db.scalar(select(Membership.id).where(Membership.store_id == me.store_id,
                                                            func.lower(Membership.login_id) == body.login_id.lower(),
                                                            Membership.id != m.id))
        if taken:
            raise HTTPException(409, "Someone in this store already uses that login ID.")
        m.login_id, m.pin_hash = body.login_id.lower(), hash_pin(body.pin)
        _audit(db, me.employee_id, "set_pin", {"membership_id": m.id, "login_id": m.login_id}, me.store_id)
    return {"ok": True}


# ---------------------------------------------------------------- positions

@router.get("/positions")
async def positions(me: Desk) -> dict:
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Position).where(Position.store_id == me.store_id).order_by(Position.id))).all()
        counts = dict((await db.execute(select(Membership.position_id, func.count()).where(
            Membership.store_id == me.store_id, Membership.status == "active").group_by(Membership.position_id))).all())
    return {
        "positions": [{"id": p.id, "name": p.name, "permissions": sorted(ALL if p.is_owner else p.permissions or []),
                       "limits": p.limits or {}, "is_owner": p.is_owner, "built_in": p.built_in,
                       "members": counts.get(p.id, 0), "summary": describe(ALL if p.is_owner else p.permissions or [])}
                      for p in rows],
        "catalogue": [{"key": k, "group": g, "label": label, "help": h} for k, (g, label, h) in PERMISSIONS.items()],
        "owner_only": sorted(OWNER_ONLY),
        "limits": [{"key": k, "label": v} for k, v in LIMITS.items()],
        "templates": [{"name": n, **t} for n, t in TEMPLATES.items()],
    }


class PositionIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    permissions: list[str] = []
    limits: dict[str, str | int | float | None] = {}


def _clean(body: PositionIn) -> tuple[list[str], dict]:
    unknown = set(body.permissions) - ALL
    if unknown:
        raise HTTPException(400, f"Unknown permissions: {', '.join(sorted(unknown))}.")
    limits = {}
    for k, v in body.limits.items():
        if k not in LIMITS:
            raise HTTPException(400, f"Unknown limit {k}.")
        if v in (None, ""):
            continue
        try:
            amount = Decimal(str(v))
        except InvalidOperation as e:
            raise HTTPException(400, f"{LIMITS[k]} must be an amount in rupees.") from e
        if amount < 0:
            raise HTTPException(400, f"{LIMITS[k]} can't be negative.")
        limits[k] = int(amount)
    return sorted(set(body.permissions)), limits


@router.post("/positions")
async def create_position(body: PositionIn, me: PositionAdmin) -> dict:
    perms, limits = _clean(body)
    async with SessionLocal() as db, db.begin():
        if await db.scalar(select(Position.id).where(Position.store_id == me.store_id,
                                                     func.lower(Position.name) == body.name.strip().lower())):
            raise HTTPException(409, "There is already a position with that name.")
        p = Position(store_id=me.store_id, name=body.name.strip(), permissions=perms, limits=limits)
        db.add(p)
        _audit(db, me.employee_id, "create_position", {"name": p.name, "permissions": perms, "limits": limits},
               me.store_id)
        await db.flush()
        return {"id": p.id}


@router.patch("/positions/{position_id}")
async def update_position(position_id: int, body: PositionIn, me: PositionAdmin) -> dict:
    perms, limits = _clean(body)
    async with SessionLocal() as db, db.begin():
        p = await _position(db, me, position_id)
        if p.is_owner:
            raise HTTPException(403, "The Owner position always has every permission.")
        clash = await db.scalar(select(Position.id).where(Position.store_id == me.store_id, Position.id != p.id,
                                                          func.lower(Position.name) == body.name.strip().lower()))
        if clash:
            raise HTTPException(409, "There is already a position with that name.")
        p.name, p.permissions, p.limits = body.name.strip(), perms, limits
        _audit(db, me.employee_id, "update_position", {"id": p.id, "name": p.name, "permissions": perms,
                                                        "limits": limits}, me.store_id)
    events.publish({"type": "team", "what": "position_changed"}, store_id=me.store_id)
    return {"ok": True}


@router.delete("/positions/{position_id}")
async def delete_position(position_id: int, me: PositionAdmin) -> dict:
    async with SessionLocal() as db, db.begin():
        p = await _position(db, me, position_id)
        if p.is_owner:
            raise HTTPException(403, "The Owner position can't be removed.")
        used = await db.scalar(select(func.count()).select_from(Membership).where(Membership.position_id == p.id))
        invited = await db.scalar(select(func.count()).select_from(Invite).where(Invite.position_id == p.id))
        if used or invited:
            raise HTTPException(409, "Move everyone off this position first.")
        await db.delete(p)
        _audit(db, me.employee_id, "delete_position", {"name": p.name}, me.store_id)
    return {"ok": True}


# ---------------------------------------------------------------- store settings

@router.get("/store")
async def store_info(me: Me) -> dict:
    from app.rules.engine import rules

    async with SessionLocal() as db:
        s = await db.get(Store, me.store_id)
    out = {"id": s.id, "name": s.name, "city": s.city, "address": s.address, "phone": s.phone, "gstin": s.gstin}
    if me.can("manage_team"):
        out["code"] = s.code  # the join code is for people who let others in
    if me.can("manage_store"):
        out["settings"] = s.settings or {}
        out["defaults"] = {"approval_limits": rules()["approval_limits"],
                           "restricted_skus": rules().get("restricted_skus", {})}
    return out


class StoreIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = None
    phone: str | None = Field(default=None, max_length=30)
    gstin: str | None = Field(default=None, max_length=20)
    approval_limits: dict[str, int | None] | None = None
    restricted_skus: dict[str, str] | None = None
    lead_time_days: int | None = Field(default=None, ge=1, le=60)


@router.patch("/store")
async def update_store(body: StoreIn, me: StoreAdmin) -> dict:
    async with SessionLocal() as db, db.begin():
        s = await db.get(Store, me.store_id, with_for_update=True)
        for field_name in ("name", "city", "address", "phone", "gstin"):
            v = getattr(body, field_name)
            if v is not None:
                setattr(s, field_name, v.strip() or None if field_name != "name" else v.strip())
        settings = dict(s.settings or {})
        if body.approval_limits is not None:
            settings["approval_limits"] = {k: int(v) for k, v in body.approval_limits.items()
                                           if k in LIMITS and v is not None and v >= 0}
        if body.restricted_skus is not None:
            settings["restricted_skus"] = {k.strip(): v.strip() for k, v in body.restricted_skus.items() if k.strip()}
        if body.lead_time_days is not None:
            settings["lead_time_days"] = body.lead_time_days
        s.settings = settings
        _audit(db, me.employee_id, "update_store", body.model_dump(exclude_none=True), me.store_id)
    return {"ok": True}


@router.post("/store/code")
async def new_code(me: StoreAdmin) -> dict:
    """A fresh join code (the old QR poster stops working)."""
    async with SessionLocal() as db, db.begin():
        s = await db.get(Store, me.store_id, with_for_update=True)
        s.code = await _new_code(db, s.city or s.name)
        _audit(db, me.employee_id, "new_store_code", {}, me.store_id)
        return {"code": s.code}


@router.post("/store/sample-catalogue")
async def sample_catalogue(me: StoreAdmin) -> dict:
    """Start with a typical MSME catalogue (with Hindi/Marathi names, prices, no stock)."""
    from seed.seed import PRODUCTS

    async with SessionLocal() as db, db.begin():
        if await db.scalar(select(func.count()).select_from(Product)):
            raise HTTPException(409, "This store already has products.")
        for sku, name, unit, price, _stock, aliases in PRODUCTS:
            p = Product(sku=sku, name=name, unit=unit, unit_price=Decimal(str(price)), aliases=list(aliases),
                        avg_cost=(Decimal(str(price)) * Decimal("0.85")).quantize(Decimal("0.01")))
            db.add(p)
            await db.flush()
            db.add(Inventory(product_id=p.id, location=get_settings().default_location, on_hand=0, reserved=0))
        _audit(db, me.employee_id, "sample_catalogue", {"products": len(PRODUCTS)}, me.store_id)
    return {"ok": True, "products": len(PRODUCTS)}
