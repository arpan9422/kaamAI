"""Per-conversation state kept in Redis: turn counter, last shipment, last
pending action. Lets "isko deliver mark karo" find the right shipment."""

import redis.asyncio as redis

from app.config import get_settings

_client: redis.Redis | None = None
TTL_SECONDS = 12 * 3600  # one shift


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(get_settings().redis_url, decode_responses=True)
    return _client


class SessionState:
    def __init__(self, session_id: str, client: redis.Redis | None = None):
        self.session_id = session_id
        self.r = client or get_redis()
        self.key = f"kaam:session:{session_id}"

    async def init(self, employee_id: int | None) -> None:
        await self.r.hset(self.key, mapping={"employee_id": employee_id or "", "turn": 0})
        await self.r.expire(self.key, TTL_SECONDS)

    async def get(self, field: str) -> str | None:
        v = await self.r.hget(self.key, field)
        return v or None

    async def get_int(self, field: str) -> int | None:
        v = await self.get(field)
        return int(v) if v else None

    async def set(self, **fields) -> None:
        await self.r.hset(self.key, mapping={k: "" if v is None else v for k, v in fields.items()})
        await self.r.expire(self.key, TTL_SECONDS)

    async def turn(self) -> int:
        return await self.get_int("turn") or 0

    async def next_turn(self) -> int:
        return int(await self.r.hincrby(self.key, "turn", 1))

    async def snapshot(self) -> dict:
        return await self.r.hgetall(self.key)
