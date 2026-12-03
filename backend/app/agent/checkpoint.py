"""LangGraph checkpoint store in our Postgres.

On Linux (Cloud Run) this is LangGraph's own AsyncPostgresSaver. psycopg's async
mode cannot run on Windows' default (Proactor) event loop, so on Windows the
same Postgres tables are used through the sync PostgresSaver, run in worker
threads. Both read and write identical checkpoints."""

import asyncio
import sys
from collections.abc import AsyncIterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver, ChannelVersions, Checkpoint, CheckpointMetadata, CheckpointTuple
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from app.config import get_settings

_saver: BaseCheckpointSaver | None = None
_pool: Any = None


def conninfo() -> str:
    """The app's DATABASE_URL in the plain form psycopg expects."""
    return get_settings().database_url.replace("+asyncpg", "").replace("+psycopg", "")


class ThreadedPostgresSaver(PostgresSaver):
    """PostgresSaver with the async API LangGraph's ainvoke needs, run in threads."""

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(self, config: RunnableConfig | None, *, filter: dict[str, Any] | None = None,
                    before: RunnableConfig | None = None, limit: int | None = None) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(lambda: list(self.list(config, filter=filter, before=before, limit=limit)))
        for item in items:
            yield item

    async def aput(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata,
                   new_versions: ChannelVersions) -> RunnableConfig:
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str,
                          task_path: str = "") -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)


async def get_checkpointer() -> BaseCheckpointSaver:
    """One shared saver per process; creates the checkpoint tables on first use."""
    global _saver, _pool
    if _saver is not None:
        return _saver
    kwargs = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    if sys.platform == "win32":
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(conninfo(), min_size=1, max_size=5, kwargs=kwargs, open=True)
        saver = ThreadedPostgresSaver(_pool)
        await asyncio.to_thread(saver.setup)
    else:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg_pool import AsyncConnectionPool

        _pool = AsyncConnectionPool(conninfo(), min_size=1, max_size=5, kwargs=kwargs, open=False)
        await _pool.open()
        saver = AsyncPostgresSaver(_pool)
        await saver.setup()
    _saver = saver
    return saver


async def close_checkpointer() -> None:
    global _saver, _pool
    if _pool is not None:
        result = _pool.close()
        if asyncio.iscoroutine(result):
            await result
    _saver, _pool = None, None
