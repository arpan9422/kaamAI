"""In-process pub/sub feeding the manager dashboard (SSE) and live voice
sessions. One process is enough for the pilot; swap for Redis pub/sub when
running several Cloud Run instances.

Every event is stamped with its store, and each subscriber hears only its own store."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.tenancy import store_or_none

_subscribers: dict[asyncio.Queue, int] = {}


@dataclass
class LiveSession:
    emit: Callable[[dict], Awaitable[None]]   # push an event to the employee's screen
    say: Callable[[str], Awaitable[None]]     # inject a note the agent then speaks
    employee_id: int | None = None
    store_id: int | None = None
    close: Callable[[str], Awaitable[None]] | None = None  # end the session (access taken away)


# Live voice sessions by session_id: lets a manager's decision reach the
# employee who asked, by voice and on their screen.
live_sessions: dict[str, LiveSession] = {}


def publish(event: dict, store_id: int | None = None) -> None:
    sid = store_id if store_id is not None else event.get("store_id", store_or_none())
    if sid is None:
        return  # an event outside any store has no audience
    data = json.loads(json.dumps({**event, "store_id": sid}, default=str))
    for q, qs in list(_subscribers.items()):
        if qs == sid and q.qsize() < 500:
            q.put_nowait(data)


def subscribe(store_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers[q] = store_id
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.pop(q, None)


async def end_sessions_of(employee_id: int, store_id: int, why: str) -> int:
    """Close a person's open voice sessions in a store (their access was taken away)."""
    ended = 0
    for live in list(live_sessions.values()):
        if live.employee_id == employee_id and live.store_id == store_id and live.close:
            await live.close(why)
            ended += 1
    return ended
