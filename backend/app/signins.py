"""A record of each sign-in (when, how, which device) for the admin page.

Saving one must never stop someone from signing in, so failures are logged and ignored.
"""

import logging
import re
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert

from app.db import SessionLocal
from app.models import SignIn

log = logging.getLogger(__name__)

# Firebase sign-ins are noticed on a request, not at the moment of signing in: remember the
# ones already saved so each is written once (the table's unique key catches the rest).
_saved: set[tuple[int, int]] = set()

_OS = [  # order matters: iPad/iPhone/Android before Mac/Linux
    (r"iPad", "iPad", "tablet"), (r"iPhone|iPod", "iPhone", "phone"),
    (r"Android(?!.*Mobile)", "Android tablet", "tablet"), (r"Android", "Android phone", "phone"),
    (r"CrOS", "Chromebook", "computer"), (r"Windows", "Windows computer", "computer"),
    (r"Macintosh|Mac OS X", "Mac", "computer"), (r"Linux", "Linux computer", "computer"),
]
_BROWSER = [
    (r"Edg(e|A|iOS)?/", "Edge"), (r"SamsungBrowser/", "Samsung Internet"), (r"OPR/|Opera", "Opera"),
    (r"Firefox/|FxiOS/", "Firefox"), (r"Chrome/|CriOS/", "Chrome"), (r"Safari/", "Safari"),
]


def device_of(ua: str | None) -> str:
    """A short, readable device name from a browser's user-agent, e.g. "Android phone · Chrome"."""
    if not ua:
        return "Unknown device"
    os_name = next((name for pat, name, _ in _OS if re.search(pat, ua)), None)
    browser = next((name for pat, name in _BROWSER if re.search(pat, ua)), None)
    if not os_name and not browser:
        return "Unknown device"
    return " · ".join(x for x in (os_name or "Unknown device", browser) if x)


async def record(employee_id: int, method: str, at: datetime, ua: str | None, store_id: int | None = None) -> None:
    key = (employee_id, int(at.timestamp()))
    if method == "firebase" and key in _saved:
        return
    try:
        async with SessionLocal() as db, db.begin():
            await db.execute(insert(SignIn).values(
                employee_id=employee_id, store_id=store_id, method=method, signed_in_at=at,
                device=device_of(ua)[:80], user_agent=(ua or "")[:300] or None,
            ).on_conflict_do_nothing())
        if method == "firebase":
            if len(_saved) > 100_000:
                _saved.clear()
            _saved.add(key)
    except Exception:  # noqa: BLE001 — a missed record must never block a sign-in
        log.exception("could not save a sign-in record")


def from_timestamp(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)
