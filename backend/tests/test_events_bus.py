"""Live events and voice sessions across Cloud Run instances, over Redis pub/sub."""

import asyncio
import json

import pytest

from app import events
from app.session_state import get_redis


@pytest.fixture
async def bus():
    await events.start()
    await asyncio.sleep(0.2)  # let the listener subscribe
    yield
    await events.stop()


async def _wait(cond, timeout=3.0):
    for _ in range(int(timeout / 0.05)):
        if cond():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_event_from_another_instance_reaches_local_desk(bus):
    q = events.subscribe(1)
    other = events.subscribe(2)
    try:
        # Another instance publishes: same channel, a different sender.
        await get_redis().publish(events.EVENTS_CHANNEL, json.dumps(
            {"from": "other-instance", "event": {"type": "activity", "tool": "check_stock", "store_id": 1}}))
        assert await _wait(lambda: q.qsize() == 1)
        assert q.get_nowait()["tool"] == "check_stock"
        assert other.qsize() == 0  # another store hears nothing
    finally:
        events.unsubscribe(q)
        events.unsubscribe(other)


async def test_own_events_are_delivered_once(bus):
    q = events.subscribe(1)
    try:
        events.publish({"type": "activity", "tool": "x"}, store_id=1)
        await asyncio.sleep(0.4)  # the Redis echo comes back and must be ignored
        assert q.qsize() == 1
    finally:
        events.unsubscribe(q)


async def test_approval_reaches_a_call_on_another_instance(bus):
    r = get_redis()
    await r.set("kaam:live:s-remote", "other-instance", ex=60)
    pubsub = r.pubsub()
    await pubsub.subscribe("kaam:to:other-instance")
    try:
        live = await events.find_session("s-remote")
        assert live is not None
        await live.say("manager approved")
        got = None
        for _ in range(60):
            m = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.05)
            if m:
                got = json.loads(m["data"])
                break
        assert got and got["session_id"] == "s-remote" and got["kind"] == "say" and got["payload"] == "manager approved"
    finally:
        await pubsub.aclose()
        await r.delete("kaam:live:s-remote")


async def test_message_for_a_local_call_is_handed_to_it(bus):
    said, closed = [], []

    async def say(t):
        said.append(t)

    async def emit(e):
        pass

    async def close(why):
        closed.append(why)

    await events.register_session("s-here", events.LiveSession(emit=emit, say=say, employee_id=7, store_id=1,
                                                                close=close))
    try:
        assert await get_redis().get("kaam:live:s-here") == events.INSTANCE
        r = get_redis()
        await r.publish(f"kaam:to:{events.INSTANCE}", json.dumps(
            {"from": "other-instance", "session_id": "s-here", "kind": "say", "payload": "done"}))
        assert await _wait(lambda: said == ["done"])
        # Access removed on another instance: this one closes the call.
        await r.publish(events.KICK_CHANNEL, json.dumps(
            {"from": "other-instance", "employee_id": 7, "store_id": 1, "why": "removed"}))
        assert await _wait(lambda: closed == ["removed"])
    finally:
        await events.unregister_session("s-here")
    assert await get_redis().get("kaam:live:s-here") is None


async def test_without_the_bus_everything_stays_local():
    assert await events.find_session("nobody") is None
    q = events.subscribe(1)
    try:
        events.publish({"type": "activity"}, store_id=1)
        assert q.qsize() == 1
    finally:
        events.unsubscribe(q)
