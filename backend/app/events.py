"""Live events for the manager dashboard (SSE) and live voice sessions, across instances.

Each instance delivers an event to its own subscribers at once, then shares it over Redis
pub/sub so the other Cloud Run instances deliver it to theirs. A voice call lives on the one
instance holding its WebSocket; a manager's decision taken on another instance reaches it
through that instance's own Redis channel.

Every event is stamped with its store, and each subscriber hears only its own store.
Without `start()` (tests, scripts) everything stays in this process."""

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.tenancy import store_or_none

log = logging.getLogger(__name__)

INSTANCE = uuid.uuid4().hex[:12]
EVENTS_CHANNEL = "kaam:events"
KICK_CHANNEL = "kaam:kick"
SESSION_TTL = 12 * 3600

_subscribers: dict[asyncio.Queue, int] = {}
_outbox: asyncio.Queue | None = None
_tasks: list[asyncio.Task] = []


@dataclass
class LiveSession:
    emit: Callable[[dict], Awaitable[None]]   # push an event to the employee's screen
    say: Callable[[str], Awaitable[None]]     # inject a note the agent then speaks
    employee_id: int | None = None
    store_id: int | None = None
    close: Callable[[str], Awaitable[None]] | None = None  # end the session (access taken away)


# Voice sessions held by THIS instance, by session_id.
live_sessions: dict[str, LiveSession] = {}


def _redis():
    from app.session_state import get_redis

    return get_redis()


def _instance_channel(instance: str) -> str:
    return f"kaam:to:{instance}"


def _send(channel: str, message: dict) -> None:
    if _outbox is not None:
        try:
            _outbox.put_nowait((channel, json.dumps({**message, "from": INSTANCE}, default=str)))
        except asyncio.QueueFull:
            log.warning("event bus: backlog full, dropping one for other instances")


def _deliver_local(data: dict) -> None:
    sid = data.get("store_id")
    for q, qs in list(_subscribers.items()):
        if qs == sid and q.qsize() < 500:
            q.put_nowait(data)


def publish(event: dict, store_id: int | None = None) -> None:
    sid = store_id if store_id is not None else event.get("store_id", store_or_none())
    if sid is None:
        return  # an event outside any store has no audience
    data = json.loads(json.dumps({**event, "store_id": sid}, default=str))
    _deliver_local(data)
    _send(EVENTS_CHANNEL, {"event": data})


def subscribe(store_id: int) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers[q] = store_id
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.pop(q, None)


# ---------------------------------------------------------------- voice sessions

async def register_session(session_id: str, live: LiveSession) -> None:
    live_sessions[session_id] = live
    if _outbox is not None:
        with contextlib.suppress(Exception):
            await _redis().set(f"kaam:live:{session_id}", INSTANCE, ex=SESSION_TTL)


async def unregister_session(session_id: str) -> None:
    live_sessions.pop(session_id, None)
    if _outbox is not None:
        with contextlib.suppress(Exception):
            key = f"kaam:live:{session_id}"
            if await _redis().get(key) == INSTANCE:
                await _redis().delete(key)


def _remote(session_id: str, instance: str) -> LiveSession:
    """Stand-in for a call held by another instance: each call is forwarded there."""
    def forward(kind: str):
        async def go(payload) -> None:
            _send(_instance_channel(instance), {"session_id": session_id, "kind": kind, "payload": payload})
        return go
    return LiveSession(emit=forward("emit"), say=forward("say"), close=forward("close"))


async def find_session(session_id: str | None) -> LiveSession | None:
    """The live voice call for this session, on this instance or another one."""
    if not session_id:
        return None
    if session_id in live_sessions:
        return live_sessions[session_id]
    if _outbox is None:
        return None
    try:
        owner = await _redis().get(f"kaam:live:{session_id}")
    except Exception:  # noqa: BLE001 — Redis down: behave as if the call isn't live
        return None
    return _remote(session_id, owner) if owner and owner != INSTANCE else None


async def _close_local(employee_id: int, store_id: int, why: str) -> int:
    ended = 0
    for live in list(live_sessions.values()):
        if live.employee_id == employee_id and live.store_id == store_id and live.close:
            await live.close(why)
            ended += 1
    return ended


async def end_sessions_of(employee_id: int, store_id: int, why: str) -> int:
    """Close a person's open voice sessions in a store (their access was taken away)."""
    _send(KICK_CHANNEL, {"employee_id": employee_id, "store_id": store_id, "why": why})
    return await _close_local(employee_id, store_id, why)


# ---------------------------------------------------------------- Redis plumbing

async def _sender() -> None:
    while True:
        channel, text = await _outbox.get()
        try:
            await _redis().publish(channel, text)
        except Exception as e:  # noqa: BLE001 — other instances miss it; this one already has it
            log.warning("event bus: publish failed: %s", e)


async def _handle(channel: str, msg: dict) -> None:
    if channel == EVENTS_CHANNEL:
        _deliver_local(msg["event"])
    elif channel == KICK_CHANNEL:
        await _close_local(msg["employee_id"], msg["store_id"], msg["why"])
    else:
        live = live_sessions.get(msg.get("session_id", ""))
        if live:
            fn = {"emit": live.emit, "say": live.say, "close": live.close}.get(msg.get("kind"))
            if fn:
                await fn(msg.get("payload"))


async def _listener() -> None:
    while True:
        pubsub = _redis().pubsub()
        try:
            await pubsub.subscribe(EVENTS_CHANNEL, KICK_CHANNEL, _instance_channel(INSTANCE))
            async for m in pubsub.listen():
                if m.get("type") != "message":
                    continue
                try:
                    msg = json.loads(m["data"])
                    if msg.get("from") == INSTANCE:
                        continue  # delivered locally already
                    await _handle(m["channel"], msg)
                except Exception as e:  # noqa: BLE001 — one bad message must not stop the bus
                    log.warning("event bus: bad message: %s", e)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("event bus: Redis listener dropped (%s); reconnecting", e)
            await asyncio.sleep(2)
        finally:
            with contextlib.suppress(Exception):
                await pubsub.aclose()


async def start() -> None:
    """Join the other instances over Redis. Called once at app startup."""
    global _outbox
    if _outbox is not None:
        return
    _outbox = asyncio.Queue(maxsize=5000)
    _tasks.extend([asyncio.create_task(_sender()), asyncio.create_task(_listener())])
    log.info("event bus: instance %s on Redis", INSTANCE)


async def stop() -> None:
    global _outbox
    for t in _tasks:
        t.cancel()
    await asyncio.gather(*_tasks, return_exceptions=True)
    _tasks.clear()
    _outbox = None
