"""AI credits per store: a free trial, top-ups, and a fixed price per AI action.

- A store starts with `credit_trial` credits that expire after `credit_trial_days`.
- Top-ups (`paid_credits`) never expire. Online payments will add to them later; until then
  an admin tops up with `python -m app.credits grant <STORE_CODE> <credits>`.
- Call `ensure(store_id)` before an AI action and `spend(...)` after it succeeds, so a failed
  call is never charged. The trial is spent first, then top-ups.
- The balance may run a little negative (to `credit_grace`), so a shift is not cut off in the
  middle of a dispatch; at or below it, `ensure` raises `CreditsPaused` and AI stops. Work
  done by hand (taps, desk pages) never needs credits.

Spends lock the store's account row, so instances running at once never lose an update.
"""

import argparse
import asyncio
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.config import get_settings
from app.db import SessionLocal
from app.models import CreditAccount, CreditEntry, Store

PAUSED_MESSAGE = "AI credits are used up. Ask the owner to recharge. Work by hand still saves."


class CreditsPaused(Exception):
    def __init__(self, message: str = PAUSED_MESSAGE) -> None:
        super().__init__(message)


@dataclass
class Balance:
    trial: int
    paid: int
    total: int
    trial_expires_at: datetime | None
    trial_days_left: int
    paused: bool
    low: bool

    def as_dict(self) -> dict:
        return asdict(self)


def price(action: str) -> int:
    return int(get_settings().credit_prices.get(action, 0))


def prices() -> dict[str, int]:
    return dict(get_settings().credit_prices)


def _now() -> datetime:
    return datetime.now(UTC)


def _balance(acc: CreditAccount) -> Balance:
    s = get_settings()
    total = acc.trial_credits + acc.paid_credits
    left = 0
    if acc.trial_credits > 0 and acc.trial_expires_at:
        left = max(0, -(-(acc.trial_expires_at - _now()).total_seconds() // 86400))  # whole days, rounded up
    return Balance(trial=acc.trial_credits, paid=acc.paid_credits, total=total,
                   trial_expires_at=acc.trial_expires_at, trial_days_left=int(left),
                   paused=total <= s.credit_grace, low=total < s.credit_low)


def _entry(db: AsyncSession, acc: CreditAccount, delta: int, kind: str, *, action: str | None = None,
           ref: str | None = None, employee_id: int | None = None, meta: dict | None = None) -> None:
    db.add(CreditEntry(store_id=acc.store_id, delta=delta, kind=kind, action=action, ref=ref,
                       balance_after=acc.trial_credits + acc.paid_credits, employee_id=employee_id,
                       meta=meta or {}))


async def _account(db: AsyncSession, store_id: int) -> CreditAccount:
    """The store's account, locked for this transaction. A store without one (made before
    credits existed, or by a test) gets its free trial now. An expired trial is cleared."""
    s = get_settings()
    made = await db.execute(insert(CreditAccount).values(
        store_id=store_id, trial_credits=s.credit_trial, paid_credits=0,
        trial_expires_at=_now() + timedelta(days=s.credit_trial_days),
    ).on_conflict_do_nothing().returning(CreditAccount.store_id))
    acc = await db.scalar(select(CreditAccount).where(CreditAccount.store_id == store_id)
                          .with_for_update().execution_options(populate_existing=True))
    if made.scalar() is not None:
        _entry(db, acc, acc.trial_credits, "trial", ref="trial")
    if acc.trial_credits > 0 and acc.trial_expires_at and acc.trial_expires_at <= _now():
        gone = acc.trial_credits
        acc.trial_credits = 0
        _entry(db, acc, -gone, "expire", ref="trial")
    return acc


def _announce(store_id: int, b: Balance) -> None:
    events.publish({"type": "credits", "credits": b.as_dict()}, store_id)


async def start_trial(store_id: int) -> Balance:
    """Give a new store its free trial (does nothing if it already has an account)."""
    async with SessionLocal() as db, db.begin():
        return _balance(await _account(db, store_id))


async def balance(store_id: int) -> Balance:
    async with SessionLocal() as db, db.begin():
        return _balance(await _account(db, store_id))


async def ensure(store_id: int | None) -> Balance | None:
    """Raise CreditsPaused if this store may not start another AI action."""
    if store_id is None:
        return None
    b = await balance(store_id)
    if b.paused:
        raise CreditsPaused()
    return b


async def spend(store_id: int | None, action: str, n: int = 1, *, employee_id: int | None = None,
                meta: dict | None = None) -> Balance | None:
    """Charge an AI action that has succeeded. Returns the new balance."""
    cost = price(action) * n
    if store_id is None or cost <= 0:
        return None
    async with SessionLocal() as db, db.begin():
        acc = await _account(db, store_id)
        from_trial = min(max(acc.trial_credits, 0), cost)
        acc.trial_credits -= from_trial
        acc.paid_credits -= cost - from_trial
        _entry(db, acc, -cost, "usage", action=action, employee_id=employee_id,
               meta={**(meta or {}), **({"count": n} if n != 1 else {})})
        b = _balance(acc)
    _announce(store_id, b)
    return b


async def grant(store_id: int, kind: str, credits: int, *, ref: str, employee_id: int | None = None,
                note: str | None = None) -> bool:
    """Add (or with a negative number, remove) top-up credits. Idempotent per (kind, ref):
    a second grant with the same ref does nothing and returns False."""
    async with SessionLocal() as db, db.begin():
        acc = await _account(db, store_id)
        seen = await db.scalar(select(CreditEntry.id).where(
            CreditEntry.store_id == store_id, CreditEntry.kind == kind, CreditEntry.ref == ref))
        if seen:
            return False
        acc.paid_credits += credits
        _entry(db, acc, credits, kind, ref=ref, employee_id=employee_id, meta={"note": note} if note else {})
        b = _balance(acc)
    _announce(store_id, b)
    return True


async def extend_trial(store_id: int, days: int, *, ref: str, note: str | None = None) -> bool:
    """Push the free trial's end back by `days` (from now if it has already ended). Only
    unused trial credits benefit; it adds none. Idempotent per ref."""
    async with SessionLocal() as db, db.begin():
        acc = await _account(db, store_id)
        seen = await db.scalar(select(CreditEntry.id).where(
            CreditEntry.store_id == store_id, CreditEntry.kind == "adjust", CreditEntry.ref == ref))
        if seen:
            return False
        start = max(acc.trial_expires_at or _now(), _now())
        acc.trial_expires_at = start + timedelta(days=days)
        _entry(db, acc, 0, "adjust", ref=ref,
               meta={"note": note or f"Free trial extended by {days} days", "trial_days": days})
        b = _balance(acc)
    _announce(store_id, b)
    return True


async def summary(store_id: int, days: int = 14, recent: int = 30) -> dict:
    """What the Credits page shows: balance, prices, usage per day and action, latest changes."""
    b = await balance(store_id)
    since = _now() - timedelta(days=days)
    async with SessionLocal() as db:
        day = func.date_trunc("day", func.timezone("Asia/Kolkata", CreditEntry.created_at))
        rows = (await db.execute(
            select(day.label("day"), CreditEntry.action, func.sum(-CreditEntry.delta), func.count())
            .where(CreditEntry.store_id == store_id, CreditEntry.kind == "usage", CreditEntry.created_at >= since)
            .group_by("day", CreditEntry.action).order_by("day"))).all()
        latest = (await db.scalars(select(CreditEntry).where(CreditEntry.store_id == store_id)
                                   .order_by(CreditEntry.id.desc()).limit(recent))).all()
    return {
        "balance": b.as_dict(), "prices": prices(), "grace": get_settings().credit_grace,
        "low_at": get_settings().credit_low,
        "usage": [{"day": d.date().isoformat(), "action": a, "credits": int(c), "times": int(t)} for d, a, c, t in rows],
        "recent": [{"id": e.id, "at": e.created_at, "kind": e.kind, "action": e.action, "delta": e.delta,
                    "balance_after": e.balance_after, "note": (e.meta or {}).get("note")} for e in latest],
    }


# ---------------------------------------------------------------- admin command (until online payments)

async def _store_id(code: str) -> int:
    async with SessionLocal() as db:
        sid = await db.scalar(select(Store.id).where(func.upper(Store.code) == code.upper()))
    if sid is None:
        raise SystemExit(f"No store with code {code}.")
    return sid


async def _main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="python -m app.credits", description="See or change a store's AI credits.")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grant", help="add top-up credits (a negative number takes some away)")
    g.add_argument("store_code")
    g.add_argument("credits", type=int)
    g.add_argument("--note", default=None)
    sh = sub.add_parser("show", help="print the balance")
    sh.add_argument("store_code")
    a = p.parse_args(argv)
    sid = await _store_id(a.store_code)
    if a.cmd == "grant":
        await grant(sid, "topup" if a.credits >= 0 else "adjust", a.credits,
                    ref=f"admin-{uuid.uuid4().hex[:12]}", note=a.note)
    b = await balance(sid)
    print(f"{a.store_code.upper()}: {b.total} credits (trial {b.trial}, {b.trial_days_left} days left; "
          f"top-up {b.paid}){'  AI PAUSED' if b.paused else ''}")


if __name__ == "__main__":
    asyncio.run(_main())
