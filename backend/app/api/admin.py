"""The platform admin page (/admin): every store, its people, who added whom, and AI credits,
with credit top-ups and trial extensions. Only for whoever holds ADMIN_KEY.

Sign-in is separate from store sign-in: the key is exchanged for a short-lived token with its
own audience, so a store token never opens these routes and an admin token never opens a store.
With ADMIN_KEY unset the whole thing answers 404.
"""

import hashlib
import hmac
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from app import credits
from app.api import visits
from app.config import get_settings
from app.db import SessionLocal
from app.models import CreditAccount, CreditEntry, Employee, Membership, Position, SignIn, Store

AUDIENCE = "kaamai-admin"
MANAGER_PERMS = {"approve", "manage_team", "see_money", "see_costs"}

router = APIRouter(prefix="/api/admin")

# ---------------------------------------------------------------- sign-in

# Failed key attempts: per client and in total, so guessing stays slow even across many IPs.
# (The key is long and random; this is a second line, kept per instance.)
_FAILS: dict[str, deque[float]] = defaultdict(deque)
_ALL_FAILS: deque[float] = deque()
WINDOW, PER_CLIENT, OVERALL = 15 * 60, 5, 30


def _enabled() -> str:
    key = get_settings().admin_key
    if not key:
        raise HTTPException(404, "Not Found")
    return key


def _client(request: Request) -> str:
    # Cloud Run's front end appends the caller's address last; earlier entries can be forged.
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")


def _prune(q: deque[float], now: float) -> deque[float]:
    while q and now - q[0] > WINDOW:
        q.popleft()
    return q


class KeyIn(BaseModel):
    key: str = Field(min_length=1, max_length=500)


@router.post("/login")
async def admin_login(body: KeyIn, request: Request) -> dict:
    key = _enabled()
    now, who = time.monotonic(), _client(request)
    if len(_prune(_FAILS[who], now)) >= PER_CLIENT or len(_prune(_ALL_FAILS, now)) >= OVERALL:
        raise HTTPException(429, "Too many wrong tries. Wait 15 minutes.")
    ok = hmac.compare_digest(hashlib.sha256(body.key.encode()).digest(), hashlib.sha256(key.encode()).digest())
    if not ok:
        _FAILS[who].append(now)
        _ALL_FAILS.append(now)
        raise HTTPException(401, "That admin key is wrong.")
    s = get_settings()
    t = datetime.now(UTC)
    token = jwt.encode({"sub": "admin", "aud": AUDIENCE, "iat": t, "exp": t + timedelta(hours=s.admin_token_hours),
                        # Tied to the key: changing ADMIN_KEY signs every admin out.
                        "kh": hashlib.sha256(key.encode()).hexdigest()[:16]},
                       s.auth_secret, algorithm="HS256")
    return {"token": token, "hours": s.admin_token_hours}


async def admin_only(authorization: str | None = Header(None)) -> None:
    key = _enabled()
    token = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    try:
        claims = jwt.decode(token, get_settings().auth_secret, algorithms=["HS256"], audience=AUDIENCE)
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, "Admin sign-in needed.") from e
    if claims.get("sub") != "admin" or claims.get("kh") != hashlib.sha256(key.encode()).hexdigest()[:16]:
        raise HTTPException(401, "Admin sign-in needed.")


Admin = Depends(admin_only)

# ---------------------------------------------------------------- helpers


def _now() -> datetime:
    return datetime.now(UTC)


def _tier(p: Position) -> str:
    if p.is_owner:
        return "owner"
    return "manager" if set(p.permissions or []) & MANAGER_PERMS else "floor"


def _bal(acc: CreditAccount | None) -> dict | None:
    """The balance as stored, without touching the account (no lock, no lazy trial expiry)."""
    if acc is None:
        return None
    s = get_settings()
    trial = acc.trial_credits if not (acc.trial_expires_at and acc.trial_expires_at <= _now()) else 0
    total = trial + acc.paid_credits
    left = 0
    if trial > 0 and acc.trial_expires_at:
        left = int(max(0, -(-(acc.trial_expires_at - _now()).total_seconds() // 86400)))
    return {"trial": trial, "paid": acc.paid_credits, "total": total, "trial_days_left": left,
            "trial_expires_at": acc.trial_expires_at, "paused": total <= s.credit_grace, "low": total < s.credit_low}


async def _used_since(db, since: datetime, by: list | None = None):
    cols = [*(by or []), func.coalesce(func.sum(-CreditEntry.delta), 0), func.count()]
    q = select(*cols).where(CreditEntry.kind == "usage", CreditEntry.created_at >= since)
    return (await db.execute(q.group_by(*by) if by else q)).all()


# ---------------------------------------------------------------- overview


@router.get("/overview", dependencies=[Admin])
async def overview() -> dict:
    now = _now()
    async with SessionLocal() as db:
        stores = await db.scalar(select(func.count(Store.id)))
        people = await db.scalar(select(func.count(func.distinct(Membership.employee_id))))
        by_status = dict((await db.execute(select(Membership.status, func.count()).group_by(Membership.status))).all())
        active = {}
        for label, d in (("day", 1), ("week", 7), ("month", 30)):
            active[label] = await db.scalar(select(func.count(func.distinct(Membership.employee_id)))
                                            .where(Membership.last_seen_at >= now - timedelta(days=d)))
        never = await db.scalar(select(func.count()).where(Membership.status == "active",
                                                            Membership.last_seen_at.is_(None)))
        used = {}
        for label, d in (("day", 1), ("week", 7), ("month", 30)):
            c, n = (await _used_since(db, now - timedelta(days=d)))[0]
            used[label] = {"credits": int(c), "times": int(n)}
        granted = await db.scalar(select(func.coalesce(func.sum(CreditEntry.delta), 0))
                                  .where(CreditEntry.kind.in_(["topup", "adjust"]), CreditEntry.delta > 0))
        day = func.date_trunc("day", func.timezone("Asia/Kolkata", CreditEntry.created_at))
        per_day = (await db.execute(
            select(day.label("day"), CreditEntry.action, func.sum(-CreditEntry.delta), func.count())
            .where(CreditEntry.kind == "usage", CreditEntry.created_at >= now - timedelta(days=14))
            .group_by("day", CreditEntry.action).order_by("day"))).all()
        joined_day = func.date_trunc("day", func.timezone("Asia/Kolkata", Membership.requested_at))
        joins = (await db.execute(select(joined_day.label("day"), func.count())
                                  .where(Membership.requested_at >= now - timedelta(days=14))
                                  .group_by("day").order_by("day"))).all()
    return {
        "stores": stores, "people": people,
        "memberships": {k: by_status.get(k, 0) for k in ("active", "pending", "revoked", "rejected")},
        "active": active, "never_signed_in": never, "used": used, "granted": int(granted or 0),
        "usage": [{"day": d.date().isoformat(), "action": a, "credits": int(c), "times": int(t)} for d, a, c, t in per_day],
        "joins": [{"day": d.date().isoformat(), "count": int(c)} for d, c in joins],
    }


@router.get("/signed-in", dependencies=[Admin])
async def signed_in() -> list[dict]:
    """People who used KaamAI within one sign-in's life (a shift) and weren't signed out since:
    the ones who are signed in right now, most recent first."""
    now = _now()
    since = now - timedelta(hours=get_settings().token_hours)
    async with SessionLocal() as db:
        rows = (await db.scalars(
            select(Membership).where(Membership.last_seen_at >= since).order_by(Membership.last_seen_at.desc())
        )).unique().all()
    people: dict[int, dict] = {}
    for m in rows:
        e = m.employee
        if e.signed_out_at and m.last_seen_at <= e.signed_out_at:
            continue
        p = people.setdefault(e.id, {"employee_id": e.id, "name": e.name, "email": e.email, "phone": e.phone,
                                     "last_seen_at": m.last_seen_at, "stores": []})
        p["stores"].append({"id": m.store_id, "name": m.store.name, "code": m.store.code,
                            "position": m.position.name, "tier": _tier(m.position), "last_seen_at": m.last_seen_at})
    sessions = await _sign_ins(list(people), now)
    for eid, p in people.items():
        p["sign_ins"] = sessions.get(eid, [])
    return list(people.values())


async def _sign_ins(employee_ids: list[int], now: datetime, per_person: int = 5) -> dict[int, list[dict]]:
    """Each person's sign-ins that still count (after any sign-out, last 30 days), newest first."""
    if not employee_ids:
        return {}
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(SignIn, Employee.signed_out_at, Store.name).join(Employee, Employee.id == SignIn.employee_id)
            .outerjoin(Store, Store.id == SignIn.store_id)
            .where(SignIn.employee_id.in_(employee_ids), SignIn.signed_in_at >= now - timedelta(days=30))
            .order_by(SignIn.signed_in_at.desc()))).all()
    out: dict[int, list[dict]] = {}
    for s, signed_out_at, store_name in rows:
        if signed_out_at and s.signed_in_at < signed_out_at.replace(microsecond=0):
            continue
        mine = out.setdefault(s.employee_id, [])
        if len(mine) < per_person:
            mine.append({"at": s.signed_in_at, "device": s.device, "how": "PIN" if s.method == "pin" else "Email or Google",
                         "store": store_name})
    return out


@router.post("/people/{employee_id}/sign-out", dependencies=[Admin])
async def sign_out_person(employee_id: int) -> dict:
    async with SessionLocal() as db, db.begin():
        e = await db.get(Employee, employee_id)
        if e is None:
            raise HTTPException(404, "No such person.")
        e.signed_out_at = _now()
    return {"done": True, "name": e.name}


class EveryoneIn(BaseModel):
    confirm: str = Field(pattern=r"^everyone$")  # the page sends it after a second press


@router.post("/sign-out-everyone", dependencies=[Admin])
async def sign_out_everyone(_: EveryoneIn) -> dict:
    async with SessionLocal() as db, db.begin():
        n = (await db.execute(update(Employee).values(signed_out_at=_now()))).rowcount
    return {"done": True, "people": n}


@router.get("/visits", dependencies=[Admin])
async def site_visits() -> dict:
    async with SessionLocal() as db:
        return await visits.summary(db, _now())


# ---------------------------------------------------------------- stores


@router.get("/stores", dependencies=[Admin])
async def stores() -> list[dict]:
    now = _now()
    async with SessionLocal() as db:
        rows = (await db.scalars(select(Store).order_by(Store.created_at.desc(), Store.id.desc()))).all()
        accounts = {a.store_id: a for a in (await db.scalars(select(CreditAccount))).all()}
        members = (await db.scalars(select(Membership))).unique().all()
        used30 = {sid: int(c) for sid, c, _ in await _used_since(db, now - timedelta(days=30), [CreditEntry.store_id])}
    out = []
    for s in rows:
        mine = [m for m in members if m.store_id == s.id]
        owners = [m.employee.name for m in mine if m.position.is_owner and m.status == "active"]
        seen = [m.last_seen_at for m in mine if m.last_seen_at]
        out.append({
            "id": s.id, "code": s.code, "name": s.name, "city": s.city, "created_at": s.created_at,
            "owner": ", ".join(owners) or None,
            "people": sum(m.status == "active" for m in mine),
            "pending": sum(m.status == "pending" for m in mine),
            "active_week": sum(1 for m in mine if m.last_seen_at and m.last_seen_at >= now - timedelta(days=7)),
            "last_seen_at": max(seen) if seen else None,
            "credits": _bal(accounts.get(s.id)), "used_30d": used30.get(s.id, 0),
        })
    return out


async def _store(db, store_id: int) -> Store:
    s = await db.get(Store, store_id)
    if s is None:
        raise HTTPException(404, "No such store.")
    return s


@router.get("/stores/{store_id}", dependencies=[Admin])
async def store_detail(store_id: int) -> dict:
    now = _now()
    async with SessionLocal() as db:
        s = await _store(db, store_id)
        positions = (await db.scalars(select(Position).where(Position.store_id == store_id))).all()
        mine = (await db.scalars(select(Membership).where(Membership.store_id == store_id))).unique().all()
        ids = {x for m in mine for x in (m.invited_by, m.decided_by)} | {s.created_by}
        names = dict((await db.execute(select(Employee.id, Employee.name).where(Employee.id.in_(ids - {None}))))
                     .all()) if ids - {None} else {}
        # Per store: one person can belong to several stores.
        by_person_store = {eid: (int(c), int(n)) for eid, c, n in (await db.execute(
            select(CreditEntry.employee_id, func.coalesce(func.sum(-CreditEntry.delta), 0), func.count())
            .where(CreditEntry.store_id == store_id, CreditEntry.kind == "usage",
                   CreditEntry.created_at >= now - timedelta(days=30))
            .group_by(CreditEntry.employee_id))).all()}
        last_sign_in: dict[int, dict] = {}
        for si in (await db.scalars(select(SignIn).where(SignIn.employee_id.in_([m.employee_id for m in mine]))
                                    .order_by(SignIn.signed_in_at.desc()).limit(500))).all():
            last_sign_in.setdefault(si.employee_id, {"at": si.signed_in_at, "device": si.device})
    order = {"owner": 0, "manager": 1, "floor": 2}
    people = []
    for m in mine:
        used = by_person_store.get(m.employee_id, (0, 0))
        people.append({
            "membership_id": m.id, "employee_id": m.employee_id, "name": m.employee.name,
            "email": m.employee.email, "phone": m.employee.phone, "login_id": m.login_id,
            "position": m.position.name, "tier": _tier(m.position), "status": m.status,
            "requested_at": m.requested_at, "joined_at": m.joined_at, "last_seen_at": m.last_seen_at,
            "added_by": names.get(m.invited_by) or names.get(m.decided_by),
            "how": "invite" if m.invited_by else "approved request" if m.decided_by else
                   "started the store" if m.employee_id == s.created_by else "seeded",
            "credits_30d": used[0], "ai_actions_30d": used[1],
            "last_sign_in": last_sign_in.get(m.employee_id),
        })
    people.sort(key=lambda p: (order[p["tier"]], p["status"] != "active", p["name"].lower()))
    summary = await credits.summary(store_id, days=14, recent=60)
    unassigned = by_person_store.get(None, (0, 0))
    return {
        "store": {"id": s.id, "code": s.code, "name": s.name, "city": s.city, "address": s.address, "phone": s.phone,
                  "gstin": s.gstin, "created_at": s.created_at, "created_by": names.get(s.created_by)},
        "positions": [{"id": p.id, "name": p.name, "tier": _tier(p), "permissions": sorted(p.permissions or []),
                       "limits": p.limits or {}, "people": sum(m.position_id == p.id and m.status == "active" for m in mine)}
                      for p in sorted(positions, key=lambda p: (order[_tier(p)], p.name))],
        "people": people,
        "credits": summary,
        "unattributed_30d": {"credits": unassigned[0], "times": unassigned[1]},
    }


# ---------------------------------------------------------------- actions


class GrantIn(BaseModel):
    credits: int = Field(ge=-1_000_000, le=1_000_000)
    note: str = Field(default="", max_length=200)
    # Sent by the page once per click, so a double click or a retry adds the credits once.
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@router.post("/stores/{store_id}/credits", dependencies=[Admin])
async def give_credits(store_id: int, body: GrantIn) -> dict:
    if body.credits == 0:
        raise HTTPException(422, "Enter a number of credits other than 0.")
    async with SessionLocal() as db:
        await _store(db, store_id)
    note = body.note.strip() or ("Added by KaamAI admin" if body.credits > 0 else "Removed by KaamAI admin")
    done = await credits.grant(store_id, "topup" if body.credits > 0 else "adjust", body.credits,
                               ref=f"admin-{body.request_id}", note=note)
    return {"done": done, "balance": (await credits.balance(store_id)).as_dict()}


class TrialIn(BaseModel):
    days: int = Field(ge=1, le=90)
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@router.post("/stores/{store_id}/trial", dependencies=[Admin])
async def extend_trial(store_id: int, body: TrialIn) -> dict:
    async with SessionLocal() as db:
        await _store(db, store_id)
    done = await credits.extend_trial(store_id, body.days, ref=f"admin-trial-{body.request_id}")
    return {"done": done, "balance": (await credits.balance(store_id)).as_dict()}

