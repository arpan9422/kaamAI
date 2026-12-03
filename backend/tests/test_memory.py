"""Conversation memory: a LangGraph graph checkpointed in Postgres, one thread per worker."""

import time

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app import approvals
from app.agent import checkpoint, memory
from app.db import SessionLocal
from app.models import Employee
from app.tools import execute
from tests.conftest import user_says

RAMESH, MANAGER = 1, 3


@pytest.fixture(autouse=True)
async def clean_threads():
    saver = await checkpoint.get_checkpointer()
    for i in (RAMESH, 2, MANAGER):
        await saver.adelete_thread(f"employee:{i}")
    memory.set_summarizer(FakeListChatModel(responses=["Ramesh asked about order 4521; it was blocked (only 60 left)."]))
    yield
    memory.set_summarizer(None)


async def employee(i: int) -> Employee:
    async with SessionLocal() as db:
        return await db.get(Employee, i)


async def test_turns_are_checkpointed_and_survive_a_restart():
    await memory.record_turn(RAMESH, "s1", user="4521 ke 100 cartons bhejo", agent="Sirf 60 baaki hain.",
                             tools=[("c1", "create_shipment", {"order_ref": "4521"}, {"status": "blocked"})],
                             handle="h-1")
    memory._graph = None  # a fresh process: everything comes back from Postgres
    m = await memory.memory(RAMESH)
    kinds = [type(x) for x in m["messages"]]
    assert kinds == [HumanMessage, AIMessage, ToolMessage, AIMessage]
    assert m["messages"][1].tool_calls[0]["name"] == "create_shipment"
    assert m["messages"][2].tool_call_id == "c1"
    assert m["live_session_id"] == "s1" and m["live_handle"] == "h-1"
    assert await memory.memory(2) == {}  # other workers' threads are separate


async def test_long_memory_is_summarized_and_trimmed():
    for i in range(12):
        await memory.record_turn(RAMESH, "s1", user=f"sawaal {i}", agent=f"jawab {i}",
                                 tools=[(f"c{i}", "check_stock", {"product": "atta"}, {"ok": True})])
    m = await memory.memory(RAMESH)
    assert m["summary"].startswith("Ramesh asked about order 4521")
    assert len(m["messages"]) <= memory.SUMMARIZE_AT
    assert isinstance(m["messages"][0], HumanMessage)  # never cut between a tool call and its result


async def test_summary_failure_keeps_the_turns():
    class Broken(FakeListChatModel):
        async def ainvoke(self, *a, **k):
            raise RuntimeError("503 overloaded")

    memory.set_summarizer(Broken(responses=["x"]))
    for i in range(12):
        await memory.record_turn(RAMESH, "s1", user=f"q{i}", agent=f"a{i}",
                                 tools=[(f"c{i}", "check_stock", {}, {"ok": True})])
    m = await memory.memory(RAMESH)
    assert "summary" not in m and len(m["messages"]) == 48


async def test_resume_handle_only_for_the_same_recent_session(monkeypatch):
    await memory.save_handle(RAMESH, "s1", "h-9")
    assert await memory.resume_handle(RAMESH, "s1") == "h-9"
    assert await memory.resume_handle(RAMESH, "other") is None
    assert await memory.resume_handle(2, "s1") is None
    monkeypatch.setattr(time, "time", lambda: 10**12)  # long after
    assert await memory.resume_handle(RAMESH, "s1") is None


async def test_briefing_uses_records_and_marks_memory_as_unverified(ctx):
    await user_says(ctx, "sharma traders ka naya order 40 biscuit")
    await execute(ctx, "create_order", {"customer": "Sharma Traders", "items": [{"product": "glucose biscuit", "quantity": 40}]})
    await user_says(ctx, "haan")
    await execute(ctx, "confirm_action", {})

    text = await memory.briefing(await employee(RAMESH))
    assert "Waiting for manager approval: New order for Sharma Traders" in text
    assert "Earlier conversations" not in text  # nothing said yet

    boss = await memory.briefing(await employee(MANAGER))
    assert "waiting for your approval" in boss

    [task] = [t for t in await approvals.list_approvals() if "New order" in t["summary"]]
    await approvals.decide(task["id"], approver_id=MANAGER, approve=True)
    await memory.record_turn(RAMESH, ctx.session_id, user="order ka number?", agent="Order 4522 ho gaya.", tools=[])
    text = await memory.briefing(await employee(RAMESH))
    assert "Manager approved since your last chat" in text and "Order 4531 saved" in text
    assert "not proof" in text and "Order 4522 ho gaya." in text


async def test_reconnect_briefing_lists_the_open_draft(ctx):
    await user_says(ctx, "4521 ke 40 bhejo")
    await execute(ctx, "create_shipment", {"order_ref": "4521", "items": [{"quantity": 40}]})
    text = await memory.briefing(await employee(RAMESH), ctx.session_id)
    assert "waiting for the worker's yes" in text and "order 4521" in text
