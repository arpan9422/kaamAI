"""Typed tool registry. Each tool is a Pydantic input model + async handler +
risk class. Gemini sees JSON-schema function declarations; every call is
validated, run in one DB transaction and written to the audit log."""

import time
import copy
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from google.genai import types
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.agent.language import detect as detect_language
from app.db import SessionLocal
from app.models import AuditEvent
from app.permissions import PERMISSIONS, TOOL_PERMISSION, Member
from app.session_state import SessionState

log = logging.getLogger(__name__)

Risk = Literal["low", "medium", "high"]


@dataclass
class ToolContext:
    session_id: str
    employee_id: int | None
    state: SessionState
    # Transcript of what the employee said in the current turn.
    user_utterance: Callable[[], str] = lambda: ""
    emit: Callable[[dict], Awaitable[None]] | None = None
    extra: dict = field(default_factory=dict)
    # The caller's position in this store (permissions, limits). None for system work.
    member: Member | None = None


Handler = Callable[[ToolContext, AsyncSession, Any], Awaitable[dict]]


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Handler
    risk: Risk

    def declaration(self) -> types.FunctionDeclaration:
        return types.FunctionDeclaration(
            name=self.name,
            description=self.description,
            parameters_json_schema=inline_schema(self.input_model.model_json_schema()),
        )


TOOLS: dict[str, Tool] = {}


class WriteArgs(BaseModel):
    """Base for tools that change data: lets the model flag what it misheard."""

    uncertain_fields: list[str] = Field(
        default_factory=list,
        description="Names of any fields you are NOT sure you heard correctly (e.g. ['quantity']). "
                    "If any are listed, nothing is drafted and you must ask the employee to repeat them.")


def tool(name: str, description: str, input_model: type[BaseModel], risk: Risk):
    def wrap(fn: Handler) -> Handler:
        TOOLS[name] = Tool(name, description, input_model, fn, risk)
        return fn

    return wrap


def inline_schema(schema: dict) -> dict:
    """Resolve $refs and drop pydantic titles so the schema is self-contained."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            node = dict(node)
            # Optional[X] -> X (optionality is already expressed by "required").
            variants = node.get("anyOf")
            if variants and any(v.get("type") == "null" for v in variants):
                rest = [v for v in variants if v.get("type") != "null"]
                if len(rest) == 1:
                    node.pop("anyOf")
                    node = {**rest[0], **node}
                    if node.get("default") is None:
                        node.pop("default", None)
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def declarations() -> list[types.FunctionDeclaration]:
    return [t.declaration() for t in TOOLS.values()]


async def execute(ctx: ToolContext, name: str, args: dict | None) -> dict:
    args = args or {}
    started = time.perf_counter()
    result = await _run(ctx, name, args)
    took_ms = round((time.perf_counter() - started) * 1000, 1)

    status = result.get("status", "ok")
    audit_status = status if status in ("blocked", "error") else "ok"
    async with SessionLocal() as db, db.begin():
        ev = AuditEvent(session_id=ctx.session_id, actor_id=ctx.employee_id, tool=name,
                        input=_jsonable(args), result=_jsonable(result), status=audit_status)
        db.add(ev)
        await db.flush()
        event_id, at = ev.id, ev.created_at
    if ctx.emit:
        await ctx.emit({"type": "tool_result", "tool": name, "args": args, "result": result, "ms": took_ms})
    events.publish({"type": "activity", "id": event_id, "at": at, "session_id": ctx.session_id,
                    "employee_id": ctx.employee_id, "tool": name, "args": args, "result": result,
                    "status": audit_status})
    # Tell the voice model which language the worker just spoke, so the read-back is in it.
    lang = detect_language(ctx.user_utterance())
    return {"reply_language": f"{lang}: say this to the employee in {lang}", **result} if lang else result


async def _run(ctx: ToolContext, name: str, args: dict) -> dict:
    t = TOOLS.get(name)
    if t is None:
        return {"ok": False, "status": "error", "error": f"Unknown tool {name}"}
    try:
        parsed = t.input_model.model_validate(args)
    except ValidationError as e:
        return {"ok": False, "status": "error", "error": "Invalid arguments",
                "details": e.errors(include_url=False)}

    needed = TOOL_PERMISSION.get(name)
    if needed and ctx.member is not None and not any(ctx.member.can(p) for p in needed):
        return {"ok": False, "status": "blocked", "reason": "not_permitted",
                "error": f"A {ctx.member.position} can't {PERMISSIONS[needed[0]][1].lower()} here. "
                         "Say so plainly and suggest asking a manager."}

    unsure = getattr(parsed, "uncertain_fields", None)
    if unsure:  # Confidence gate: never act on a guess.
        return {"ok": False, "status": "needs_clarification", "uncertain_fields": unsure,
                "question": f"Ask the employee to repeat: {', '.join(unsure)}. Do not guess."}
    try:
        async with SessionLocal() as db, db.begin():
            return await t.handler(ctx, db, parsed)
    except Exception as e:  # noqa: BLE001 — the agent must get a spoken-friendly error
        log.exception("tool %s failed", name)
        return {"ok": False, "status": "error", "error": str(e)}


def _jsonable(v):
    return json.loads(json.dumps(v, default=str))
