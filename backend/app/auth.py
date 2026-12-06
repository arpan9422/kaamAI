"""Who is calling, and in which store. One switch (AUTH_MODE):

- simple   : store code + login ID + 4-6 digit PIN (hashed with PBKDF2); the server issues a
             signed token (HS256) valid for one shift, for that store only.
- firebase : the app signs in with Firebase Auth (email/password or Google); the server
             verifies the Firebase ID token and finds the person by uid, then email.
- both     : either kind of token works (Firebase for everyone, PINs for shared floor phones).

A token says who the person is. The store comes from the `X-Store` header (or `?store=`
for the voice socket and live feed; a PIN token is tied to its store). The person's
membership in that store must be active, checked on every request, so taking someone's
access away works at once. IDs sent by the browser are never trusted on their own.
"""

import asyncio
import base64
import hashlib
import hmac
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Header, HTTPException, Query, WebSocket
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Employee, Membership, Store
from app.permissions import Member, resolve_limits
from app.tenancy import set_store

log = logging.getLogger(__name__)
PBKDF2_ROUNDS = 200_000

# Kept for imports elsewhere: the caller in a store.
User = Member


@dataclass(frozen=True)
class Person:
    """Who signed in, before choosing a store."""

    id: int | None          # None: a Firebase account with no KaamAI person yet
    name: str
    email: str
    pin_store: int | None = None  # a PIN token only works in its own store


# ---------------------------------------------------------------- PINs

def hash_pin(pin: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_pin(pin: str, stored: str | None) -> bool:
    try:
        _, rounds, salt, digest = (stored or "").split("$")
        check = hashlib.pbkdf2_hmac("sha256", pin.encode(), base64.b64decode(salt), int(rounds))
        return hmac.compare_digest(check, base64.b64decode(digest))
    except ValueError:
        return False


def make_token(employee_id: int, store_id: int) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode({"sub": str(employee_id), "st": store_id, "iat": now,
                       "exp": now + timedelta(hours=s.token_hours)}, s.auth_secret, algorithm="HS256")


async def login_with_pin(store_code: str, login_id: str, pin: str) -> tuple[Member, str]:
    async with SessionLocal() as db:
        q = select(Membership).join(Store, Store.id == Membership.store_id).where(
            func.lower(Membership.login_id) == login_id.strip().lower())
        if store_code.strip():
            m = await db.scalar(q.where(func.upper(Store.code) == store_code.strip().upper()))
        else:
            # No store code: fine when the login ID is used in only one store.
            found = (await db.scalars(q.limit(2))).all()
            if len(found) > 1:
                raise HTTPException(401, "Enter your store code too: that login ID is used in more than one store.")
            m = found[0] if found else None
        # Same message whatever was wrong, so a wrong code, ID or PIN look alike.
        if not m or m.status != "active" or not verify_pin(pin, m.pin_hash):
            raise HTTPException(401, "That store code, login ID and PIN don't match.")
        member = await member_from(db, m)
    return member, make_token(member.employee_id, member.store_id)


# ---------------------------------------------------------------- Firebase

_firebase_ready = False


def _firebase():
    global _firebase_ready
    import firebase_admin
    from firebase_admin import auth as fb_auth

    if not _firebase_ready:
        opts = {"projectId": get_settings().firebase_project_id} if get_settings().firebase_project_id else None
        # Credentials: Application Default Credentials (Cloud Run's service account, or
        # GOOGLE_APPLICATION_CREDENTIALS pointing at a service-account JSON locally).
        firebase_admin.initialize_app(options=opts)
        _firebase_ready = True
    return fb_auth


@dataclass(frozen=True)
class FirebaseIdentity:
    uid: str
    email: str
    name: str
    email_verified: bool
    auth_time: int = 0  # when they actually signed in (stays the same as the token refreshes)


async def firebase_identity(id_token: str | None) -> FirebaseIdentity:
    if not id_token:
        raise HTTPException(401, "Please sign in.")
    try:
        claims = await asyncio.to_thread(_firebase().verify_id_token, id_token)
    except Exception as e:  # noqa: BLE001 — any verification failure is a 401
        raise HTTPException(401, "Sign-in expired or invalid. Please sign in again.") from e
    return FirebaseIdentity(uid=claims["uid"], email=(claims.get("email") or "").lower(),
                            name=claims.get("name") or "", email_verified=bool(claims.get("email_verified")),
                            auth_time=int(claims.get("auth_time") or claims.get("iat") or 0))


async def employee_for(who: FirebaseIdentity, db, *, create: bool = False, name: str = "",
                       language: str | None = None) -> Employee | None:
    """The person behind this Firebase account: by uid, else by email (linking it).
    With create=True a new person is made (when they start or join a store)."""
    e = await db.scalar(select(Employee).where(Employee.firebase_uid == who.uid))
    if e is None and who.email:
        e = await db.scalar(select(Employee).where(func.lower(Employee.email) == who.email,
                                                   Employee.firebase_uid.is_(None)))
        if e is not None:
            e.firebase_uid = who.uid  # link on first sign-in
    if e is None and create:
        e = Employee(name=(name or who.name or who.email.split("@")[0]).strip(), email=who.email or None,
                     firebase_uid=who.uid, preferred_language=language or "hinglish")
        db.add(e)
        await db.flush()
    return e


def is_firebase_token(token: str) -> bool:
    """Firebase ID tokens are RS256 with a key id; our PIN tokens are HS256."""
    try:
        return jwt.get_unverified_header(token).get("alg") == "RS256"
    except jwt.InvalidTokenError:
        return False


# ---------------------------------------------------------------- resolving the caller

def _check_not_signed_out(emp: Employee | None, signed_in_at: int) -> None:
    """The admin signed this person out after this sign-in: it no longer works."""
    if emp is not None and emp.signed_out_at and signed_in_at < int(emp.signed_out_at.timestamp()):
        raise HTTPException(401, "You were signed out. Please sign in again.")


async def person_from_token(token: str | None, user_agent: str | None = None) -> Person:
    if not token:
        raise HTTPException(401, "Please sign in.")
    s = get_settings()
    if s.auth_mode == "firebase" or (s.auth_mode == "both" and is_firebase_token(token)):
        who = await firebase_identity(token)
        async with SessionLocal() as db, db.begin():
            e = await employee_for(who, db)
        _check_not_signed_out(e, who.auth_time)
        if e is not None and who.auth_time:
            from app import signins
            await signins.record(e.id, "firebase", signins.from_timestamp(who.auth_time), user_agent)
        return Person(id=e.id if e else None, name=e.name if e else who.name, email=who.email)
    try:
        claims = jwt.decode(token, s.auth_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as e:
        raise HTTPException(401, "Your shift session expired. Please sign in again.") from e
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, "Please sign in.") from e
    async with SessionLocal() as db:
        emp = await db.get(Employee, int(claims["sub"]))
    if not emp or "st" not in claims:
        raise HTTPException(401, "Please sign in.")
    _check_not_signed_out(emp, int(claims.get("iat") or 0))
    return Person(id=emp.id, name=emp.name, email=emp.email or "", pin_store=int(claims["st"]))


async def member_from(db, m: Membership) -> Member:
    from app.rules.engine import rules

    pos, store = m.position, m.store
    return Member(employee_id=m.employee_id, name=m.employee.name, store_id=m.store_id, store_name=store.name,
                  membership_id=m.id, position=pos.name, permissions=frozenset(pos.permissions or []),
                  is_owner=pos.is_owner, language=m.employee.preferred_language,
                  limits=resolve_limits(pos.limits, store.settings, rules()["approval_limits"]))


async def load_member(db, employee_id: int | None) -> Member | None:
    """A person's membership in the current store, whatever its status (for re-checking
    a request someone made earlier, e.g. when a manager approves it)."""
    from app.tenancy import store_or_none

    sid = store_or_none()
    if not employee_id or sid is None:
        return None
    m = await db.scalar(select(Membership).where(Membership.employee_id == employee_id, Membership.store_id == sid))
    return await member_from(db, m) if m else None


async def member_in(person: Person, store_id: int | None) -> Member:
    """The person's active membership in the store (or their only store if none was named)."""
    if person.id is None:
        raise HTTPException(403, "Start a store or join one first.")
    if person.pin_store is not None:
        if store_id is not None and store_id != person.pin_store:
            raise HTTPException(403, "This sign-in is for another store.")
        store_id = person.pin_store
    async with SessionLocal() as db, db.begin():
        q = select(Membership).where(Membership.employee_id == person.id)
        if store_id is not None:
            m = await db.scalar(q.where(Membership.store_id == store_id))
        else:
            mine = (await db.scalars(q)).all()
            active = [x for x in mine if x.status == "active"]
            if len(active) > 1:
                raise HTTPException(409, "Choose a store first.")
            if not active and not mine:
                raise HTTPException(403, "Start a store or join one first.")
            # One active store; or none, and the first request's status explains why below.
            m = active[0] if active else next((x for x in mine if x.status == "pending"), mine[0])
        if m is None:
            raise HTTPException(403, "You are not part of this store.")
        if m.status == "pending":
            raise HTTPException(403, "Your request to join is waiting for a manager's approval.")
        if m.status != "active":
            raise HTTPException(403, "You no longer have access to this store. Ask the owner.")
        now = datetime.now(UTC)
        signed_out = m.employee.signed_out_at
        if (not m.last_seen_at or now - m.last_seen_at > timedelta(minutes=5)
                or (signed_out and m.last_seen_at <= signed_out)):
            m.last_seen_at = now
        member = await member_from(db, m)
    set_store(member.store_id)
    return member


def _bearer(authorization: str | None) -> str | None:
    return authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None


def _store_param(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError as e:
        raise HTTPException(400, "Bad store id.") from e


async def current_person(authorization: str | None = Header(None),
                         user_agent: str | None = Header(None),
                         token: str | None = Query(None, include_in_schema=False)) -> Person:
    return await person_from_token(_bearer(authorization) or token, user_agent)


async def current_user(authorization: str | None = Header(None),
                       x_store: str | None = Header(None),
                       user_agent: str | None = Header(None),
                       token: str | None = Query(None, include_in_schema=False),
                       store: str | None = Query(None, include_in_schema=False)) -> Member:
    """Bearer header; `?token=` and `?store=` for things a browser can't add headers to."""
    person = await person_from_token(_bearer(authorization) or token, user_agent)
    return await member_in(person, _store_param(x_store or store))


def requires(*permissions: str):
    """Dependency: the caller must hold every one of these permissions in this store."""
    async def check(member: Member = Depends(current_user)) -> Member:
        missing = [p for p in permissions if not member.can(p)]
        if missing:
            from app.permissions import PERMISSIONS
            raise HTTPException(403, f"Your position ({member.position}) can't do this: "
                                     f"{', '.join(PERMISSIONS[p][1].lower() for p in missing)}.")
        return member
    return check


async def manager_only(member: Member = Depends(current_user)) -> Member:
    """The manager desk: anyone whose position approves, runs the team or sees the money."""
    if not member.is_manager:
        raise HTTPException(403, "Your position doesn't have the manager desk.")
    return member


async def websocket_user(ws: WebSocket) -> Member | None:
    try:
        person = await person_from_token(ws.query_params.get("token"), (getattr(ws, "headers", None) or {}).get("user-agent"))
        return await member_in(person, _store_param(ws.query_params.get("store")))
    except HTTPException:
        return None
