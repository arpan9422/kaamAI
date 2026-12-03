"""In-process pub/sub feeding the manager dashboard (SSE) and live voice
sessions. One process is enough for the pilot; swap for Redis pub/sub when
running several Cloud Run instances."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

_subscribers: set[asyncio.Queue] = set()

@dataclass
class LiveSession:
    emit: Callable[[dict], Awaitable[None]]   # push an event to the employee's screen
    say: Callable[[str], Awaitable[None]]     # inject a note the agent then speaks


# Live voice sessions by session_id: lets a manager's decision reach the
# employee who asked, by voice and on their screen.
live_sessions: dict[str, LiveSession] = {}


def publish(event: dict) -> None:
    data = json.loads(json.dumps(event, default=str))
    for q in list(_subscribers):
        if q.qsize() < 500:
            q.put_nowait(data)


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers.add(q)
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.discard(q)
