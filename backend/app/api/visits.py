"""Website visits for the admin page: the browser reports each page it opens.

Kept small on purpose: no cookie, nothing stored on the device and no IP address saved. The
visitor is a hash of the address, the browser and today's date with a server secret, so the
same person counts once a day and can't be followed from one day to the next.
"""

import hashlib
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.models import PageView

router = APIRouter(prefix="/api")

IST = ZoneInfo("Asia/Kolkata")
BOTS = re.compile(r"bot|crawl|spider|slurp|preview|headless|lighthouse|curl|python|wget", re.I)
PHONE = re.compile(r"mobi|android|iphone|ipad", re.I)
PAGE = re.compile(r"^[a-z][a-z-]{0,29}$")
# Pages whose second part is private (an invite link) or one of many codes: grouped as one.
HIDDEN = {"join": ":code", "invite": ":token"}
AREAS = {"login", "start", "stores", "employee", "manager", *HIDDEN}

# Per client, per instance: enough for anyone clicking around, too little to flood the table.
_SEEN: dict[str, deque[float]] = defaultdict(deque)
WINDOW, PER_CLIENT = 10 * 60, 120


def group_path(path: str) -> str | None:
    """The page, grouped. None for pages we don't count (the admin page itself)."""
    parts = [p for p in urlsplit(path).path.split("/") if p][:2]
    if not parts:
        return "/"
    area = parts[0].lower()
    if area == "admin":
        return None
    if area not in AREAS:
        return "/other"
    if len(parts) == 1:
        return f"/{area}"
    page = HIDDEN.get(area) or (parts[1].lower() if PAGE.match(parts[1].lower()) else ":page")
    return f"/{area}/{page}"


def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")


class VisitIn(BaseModel):
    path: str = Field(max_length=300)
    referrer: str = Field(default="", max_length=500)
    signed_in: bool = False


@router.post("/visit", status_code=204)
async def visit(body: VisitIn, request: Request) -> Response:
    done = Response(status_code=204)
    ua = request.headers.get("user-agent", "")
    path = group_path(body.path)
    if not ua or BOTS.search(ua) or path is None:
        return done
    who, now = _client(request), time.monotonic()
    q = _SEEN[who]
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= PER_CLIENT:
        return done
    q.append(now)
    if len(_SEEN) > 50_000:  # forget idle clients so this stays small
        for k in [k for k, v in _SEEN.items() if not v]:
            del _SEEN[k]

    day = datetime.now(IST).date().isoformat()
    visitor = hashlib.sha256(f"{get_settings().auth_secret}|{day}|{who}|{ua}".encode()).hexdigest()[:16]
    ref = urlsplit(body.referrer).hostname if body.referrer.startswith(("http://", "https://")) else None
    if ref and ref == request.url.hostname:
        ref = None
    async with SessionLocal() as db:
        db.add(PageView(path=path, visitor=visitor, referrer=(ref or "")[:100] or None,
                        device="phone" if PHONE.search(ua) else "desktop", signed_in=body.signed_in))
        await db.commit()
    return done


async def summary(db, now: datetime) -> dict:
    """Traffic for the admin page: totals, 14 days by day, top pages and where people came from."""
    def since(days: int):
        return PageView.created_at >= now - timedelta(days=days)

    # Visitors count once per day (the hash changes daily), so longer spans add up the days.
    day = func.date_trunc("day", func.timezone("Asia/Kolkata", PageView.created_at))
    daily = select(day.label("day"), func.count().label("views"),
                   func.count(func.distinct(PageView.visitor)).label("visitors"))
    totals = {}
    for label, d in (("day", 1), ("week", 7), ("month", 30)):
        rows = (await db.execute(daily.where(since(d)).group_by("day"))).all()
        totals[label] = {"views": sum(r.views for r in rows), "visitors": sum(r.visitors for r in rows)}
    per_day = (await db.execute(daily.where(since(14)).group_by("day").order_by("day"))).all()

    async def top(col, n=8, *where):
        q = (select(col, func.count(), func.count(func.distinct(PageView.visitor)))
             .where(since(30), *where).group_by(col).order_by(func.count().desc()).limit(n))
        return [{"name": k, "views": int(v), "visitors": int(u)} for k, v, u in (await db.execute(q)).all()]

    devices = dict((await db.execute(select(PageView.device, func.count()).where(since(30))
                                     .group_by(PageView.device))).all())
    signed = dict((await db.execute(select(PageView.signed_in, func.count()).where(since(30))
                                    .group_by(PageView.signed_in))).all())
    return {
        "totals": totals,
        "days": [{"day": r.day.date().isoformat(), "views": int(r.views), "visitors": int(r.visitors)} for r in per_day],
        "pages": await top(PageView.path, 10),
        "referrers": await top(PageView.referrer, 8, PageView.referrer.is_not(None)),
        "devices": {"phone": int(devices.get("phone", 0)), "desktop": int(devices.get("desktop", 0))},
        "signed_in": {"yes": int(signed.get(True, 0)), "no": int(signed.get(False, 0))},
    }
