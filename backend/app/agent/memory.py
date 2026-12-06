"""Conversation memory per worker, as a LangGraph graph with Postgres checkpoints.

Gemini Live runs the spoken conversation itself (streaming audio needs a live
socket, not a request/response graph). This graph is the durable side of it:

    record turn ─▶ remember ─┬─▶ END
                             └─▶ summarize (when too long) ─▶ END

* thread  = one per worker ("employee:7"), so memory follows the person across
  sessions, devices and server restarts.
* state   = the recent turns as LangChain messages (employee, tool calls with
  their results, agent replies), a rolling summary of older turns, and the
  Gemini Live resumption handle for the current session.
* summarize condenses older turns with Gemini (with model fallbacks) and drops
  them from the state, so the memory stays small.

At the start of a session, `briefing()` gives the agent what is true now (from
the database) plus what was talked about (from this memory, marked as such)."""

import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (AIMessage, AnyMessage, HumanMessage, RemoveMessage,
                                     ToolMessage, get_buffer_string)
from langchain_core.runnables import Runnable
from langgraph.graph import END, START, StateGraph

from app.permissions import Member  # noqa: F401  (type hints)
from langgraph.graph.message import add_messages
from sqlalchemy import select

from app.agent.checkpoint import get_checkpointer
from app.config import get_settings
from app.db import SessionLocal
from app.models import ApprovalTask, Employee, PendingAction, Shipment

log = logging.getLogger(__name__)

KEEP_RECENT = 12      # messages kept word for word
SUMMARIZE_AT = 30     # condense once the memory holds more than this
RESULT_CHARS = 500    # tool results are stored trimmed


class MemoryState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    summary: str
    live_session_id: str | None
    live_handle: str | None
    handle_at: float | None


# ---------------------------------------------------------------- summarizer

_summarizer: Runnable | None = None

SUMMARY_PROMPT = """You keep the running notes of a warehouse voice assistant's conversations with one worker.
Update the notes with the conversation below. Keep: what the worker asked for, and what the
tools confirmed (saved, sent for approval, blocked, and why), with order/shipment numbers only
when a tool result shows them. Drop anything the assistant said that no tool result supports.
Plain sentences, at most 8 lines, newest last.

Current notes:
{summary}

Conversation:
{conversation}"""


def get_summarizer() -> Runnable:
    global _summarizer
    if _summarizer is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        s = get_settings()
        from app.llm import models_for

        models = models_for("lite")  # notes are a cheap text job: the lite models first
        llms: list[BaseChatModel] = [ChatGoogleGenerativeAI(model=m, google_api_key=s.gemini_api_key, temperature=0,
                                                            max_retries=1) for m in models]
        _summarizer = llms[0].with_fallbacks(llms[1:]) if len(llms) > 1 else llms[0]
    return _summarizer


def set_summarizer(model: Runnable | None) -> None:
    """Swap the summarizer (tests use a fake chat model)."""
    global _summarizer
    _summarizer = model


# ---------------------------------------------------------------- graph

async def remember(state: MemoryState) -> dict:
    return {}  # the reducers already merged the new turn into the state


def route(state: MemoryState) -> str:
    return "summarize" if len(state.get("messages", [])) > SUMMARIZE_AT else END


async def summarize(state: MemoryState) -> dict:
    messages = state["messages"]
    # Cut at the start of a worker turn so a tool call never loses its result.
    cut = len(messages) - KEEP_RECENT
    while cut > 0 and not isinstance(messages[cut], HumanMessage):
        cut -= 1
    if cut <= 0:
        return {}
    older = messages[:cut]
    prompt = SUMMARY_PROMPT.format(summary=state.get("summary") or "(none yet)",
                                   conversation=get_buffer_string(older, human_prefix="Worker", ai_prefix="KaamAI"))
    try:
        # A system message alone is "no contents" to Gemini: send the prompt as the user turn.
        reply = await get_summarizer().ainvoke([HumanMessage(prompt)])
    except Exception:  # noqa: BLE001 - keep the turns; try again on the next one
        log.warning("memory summary failed; keeping the full turns for now", exc_info=True)
        return {}
    text = reply.content if isinstance(reply.content, str) else " ".join(
        p.get("text", "") for p in reply.content if isinstance(p, dict))
    return {"summary": text.strip(), "messages": [RemoveMessage(id=m.id) for m in older]}


def build_graph():
    g = StateGraph(MemoryState)
    g.add_node("remember", remember)
    g.add_node("summarize", summarize)
    g.add_edge(START, "remember")
    g.add_conditional_edges("remember", route, ["summarize", END])
    g.add_edge("summarize", END)
    return g


_graph = None


async def graph():
    global _graph
    if _graph is None:
        _graph = build_graph().compile(checkpointer=await get_checkpointer())
    return _graph


def thread(employee_id: int) -> dict:
    """One memory per person per store: what was said in one store stays there."""
    from app.tenancy import store_or_none

    sid = store_or_none()
    return {"configurable": {"thread_id": f"store:{sid}:employee:{employee_id}" if sid else f"employee:{employee_id}"}}


# ---------------------------------------------------------------- writing

def _trim(result: Any) -> str:
    text = json.dumps(result, ensure_ascii=False, default=str)
    return text if len(text) <= RESULT_CHARS else text[:RESULT_CHARS] + "…"


async def record_turn(employee_id: int, session_id: str, *, user: str, agent: str,
                      tools: list[tuple[str, str, dict, dict]], handle: str | None = None) -> None:
    """One finished turn: what the worker said, each tool call and result, and the reply.
    tools = [(call_id, name, args, result)]."""
    messages: list[AnyMessage] = []
    if user.strip():
        messages.append(HumanMessage(user.strip()))
    if tools:
        messages.append(AIMessage("", tool_calls=[{"id": cid, "name": name, "args": args or {}}
                                                  for cid, name, args, _ in tools]))
        messages += [ToolMessage(_trim(result), tool_call_id=cid, name=name) for cid, name, _, result in tools]
    if agent.strip():
        messages.append(AIMessage(agent.strip()))
    update: MemoryState = {"messages": messages, "live_session_id": session_id}
    if handle:
        update |= {"live_handle": handle, "handle_at": time.time()}
    if not messages and not handle:
        return
    await (await graph()).ainvoke(update, thread(employee_id))


async def save_handle(employee_id: int, session_id: str, handle: str) -> None:
    await (await graph()).aupdate_state(thread(employee_id), {
        "live_session_id": session_id, "live_handle": handle, "handle_at": time.time()}, as_node="remember")


async def memory(employee_id: int) -> MemoryState:
    snap = await (await graph()).aget_state(thread(employee_id))
    return snap.values or {}


async def resume_handle(employee_id: int, session_id: str) -> str | None:
    """The Live handle to resume this session with, if it is recent enough."""
    m = await memory(employee_id)
    if m.get("live_session_id") != session_id or not m.get("live_handle"):
        return None
    if time.time() - (m.get("handle_at") or 0) > get_settings().live_resume_minutes * 60:
        return None
    return m["live_handle"]


# ---------------------------------------------------------------- briefing

async def facts(employee: "Member", session_id: str | None = None) -> list[str]:
    """What is true right now for this person, straight from the database."""
    out: list[str] = []
    since = datetime.now(UTC) - timedelta(hours=24)
    async with SessionLocal() as db:
        if session_id:  # reconnecting: a draft may still be waiting for the worker's yes
            drafts = (await db.scalars(select(PendingAction).where(
                PendingAction.session_id == session_id, PendingAction.status == "draft"))).all()
            out += [f"Drafted, waiting for the worker's yes (pending_action_id {pa.id}): {pa.summary}" for pa in drafts]
        waiting = (await db.scalars(select(PendingAction).where(
            PendingAction.employee_id == employee.id, PendingAction.status == "awaiting_approval")
            .order_by(PendingAction.id.desc()).limit(4))).all()
        out += [f"Waiting for manager approval: {pa.summary}" for pa in waiting]

        decided = (await db.execute(select(ApprovalTask, PendingAction).join(PendingAction).where(
            PendingAction.employee_id == employee.id, ApprovalTask.status != "pending",
            ApprovalTask.decided_at >= since).order_by(ApprovalTask.decided_at.desc()).limit(4))).all()
        for task, pa in decided:
            result = pa.result or {}
            extra = f" ({result['message']})" if result.get("message") else ""
            out.append(f"Manager {task.status} since your last chat: {pa.summary}{extra}")

        moving = (await db.scalars(select(Shipment).where(
            Shipment.created_by == employee.id, Shipment.status.in_(["created", "dispatched"]))
            .order_by(Shipment.id.desc()).limit(4))).all()
        for s in moving:
            what = ", ".join(f"{i.quantity} {i.product.unit} {i.product.name}" for i in s.items)
            state = "packed, not yet dispatched" if s.status == "created" else "on the way"
            out.append(f"Shipment {s.id}{f' (order {s.order_ref})' if s.order_ref else ''} to {s.destination} is {state}: {what}")

        if employee.can("approve"):
            from app.rules.engine import action_value, is_approver

            rows = (await db.execute(select(ApprovalTask, PendingAction).join(PendingAction)
                                     .where(ApprovalTask.status == "pending").order_by(ApprovalTask.id))).all()
            pending = [(t, pa) for t, pa in rows if is_approver(employee, action_value(pa.kind, pa.payload or {}))]
            if pending:
                top = "; ".join(pa.summary for _, pa in pending[:3])
                out.append(f"{len(pending)} request(s) are waiting for your approval: {top}")
    return out


async def briefing(employee: "Member", session_id: str | None = None) -> str:
    """Context for the start of a session: facts (true now) and memory (what was said)."""
    lines = ["CONTEXT AT THE START OF THIS SESSION"]
    now = await facts(employee, session_id)
    lines.append("True right now (from the records):")
    lines += [f"- {f}" for f in now] or ["- Nothing open for this person."]
    try:
        m = await memory(employee.id)
    except Exception:  # noqa: BLE001 - memory is a help, never a blocker
        log.warning("could not read conversation memory", exc_info=True)
        m = {}
    recent = [msg for msg in m.get("messages", []) if isinstance(msg, (HumanMessage, AIMessage)) and msg.content][-6:]
    if m.get("summary") or recent:
        lines.append("Earlier conversations (what was said; not proof. Check with a tool before relying on any "
                     "number, and never repeat a number that is not in the records above. They may be in another "
                     "language: answer in the language the employee speaks now, not the one used here):")
        if m.get("summary"):
            lines.append(m["summary"])
        if recent:
            lines.append(get_buffer_string(recent, human_prefix="Worker", ai_prefix="KaamAI"))
    lines.append("Use this only when it is relevant; if something important changed (an approval came "
                 "through), mention it in one sentence when you greet them.")
    return "\n".join(lines)


async def message_count(employee_id: int) -> int:
    return len((await memory(employee_id)).get("messages", []))

