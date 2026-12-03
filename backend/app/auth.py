"""Who is calling. Two modes, one switch (AUTH_MODE):

- simple   : login ID + 4-6 digit PIN (hashed with PBKDF2); the server issues a signed
             token (HS256) valid for one shift.
- firebase : the app signs in with Firebase Auth (email/password); the server verifies
             the Firebase ID token and maps it to an employee by email.

Either way the server decides who the employee is from the token; IDs sent by the
browser are never trusted."""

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
from app.models import Employee

log = logging.getLogger(__name__)
PBKDF2_ROUNDS = 200_000


@dataclass(frozen=True)
class User:
    id: int
    name: str
    role: str

    @property
    def is_manager(self) -> bool:
        return self.role == "manager"


def _user(e: Employee) -> User:
    return User(id=e.id, name=e.name, role=e.role)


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


# ---------------------------------------------------------------- simple-mode tokens

def make_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode({"sub": str(user.id), "role": user.role, "iat": now,
                       "exp": now + timedelta(hours=s.token_hours)}, s.auth_secret, algorithm="HS256")


async def login_with_pin(login_id: str, pin: str) -> tuple[User, str]:
    async with SessionLocal() as db:
        e = await db.scalar(select(Employee).where(func.lower(Employee.login_id) == login_id.strip().lower()))
    # Same message either way, so a wrong ID and a wrong PIN look alike.
    if not e or not e.active or not verify_pin(pin, e.pin_hash):
        raise HTTPException(401, "That login ID and PIN don't match.")
    user = _user(e)
    return user, make_token(user)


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


async def _firebase_user(id_token: str) -> User:
    try:
        claims = await asyncio.to_thread(_firebase().verify_id_token, id_token)
    except Exception as e:  # noqa: BLE001 — any verification failure is a 401
        raise HTTPException(401, "Sign-in expired or invalid. Please sign in again.") from e
    uid, email = claims.get("uid"), (claims.get("email") or "").lower()
    async with SessionLocal() as db, db.begin():
        e = await db.scalar(select(Employee).where(Employee.firebase_uid == uid))
        if e is None and email:
            e = await db.scalar(select(Employee).where(func.lower(Employee.email) == email))
            if e is not None:
                e.firebase_uid = uid  # link on first sign-in
        if e is None or not e.active:
            raise HTTPException(403, f"No active KaamAI employee is set up for {email or 'this account'}.")
        return _user(e)


# ---------------------------------------------------------------- resolving the caller

async def user_from_token(token: str | None) -> User:
    if not token:
        raise HTTPException(401, "Please sign in.")
    s = get_settings()
    if s.auth_mode == "firebase":
        return await _firebase_user(token)
    try:
        claims = jwt.decode(token, s.auth_secret, algorithms=["HS256"])
    except jwt.ExpiredSignatureError as e:
        raise HTTPException(401, "Your shift session expired. Please sign in again.") from e
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, "Please sign in.") from e
    async with SessionLocal() as db:
        emp = await db.get(Employee, int(claims["sub"]))
    if not emp or not emp.active:
        raise HTTPException(401, "This account is not active.")
    return _user(emp)


async def current_user(authorization: str | None = Header(None),
                       token: str | None = Query(None, include_in_schema=False)) -> User:
    """Bearer header; `?token=` for things a browser can't add headers to (live feed, images)."""
    bearer = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None
    return await user_from_token(bearer or token)


async def manager_only(user: User = Depends(current_user)) -> User:
    if not user.is_manager:
        raise HTTPException(403, "Only a manager can do this.")
    return user


async def websocket_user(ws: WebSocket) -> User | None:
    try:
        return await user_from_token(ws.query_params.get("token"))
    except HTTPException:
        return None
