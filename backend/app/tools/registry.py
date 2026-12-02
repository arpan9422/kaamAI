"""Typed tool registry. Each tool is a Pydantic input model + async handler +
risk class. Gemini sees JSON-schema function declarations; every call is
validated, run in one DB transaction and written to the audit log."""

import copy
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from google.genai import types
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models import AuditEvent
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
    t = TOOLS.get(name)
    if t is None:
        result = {"ok": False, "status": "error", "error": f"Unknown tool {name}"}
    else:
        try:
            parsed = t.input_model.model_validate(args)
        except ValidationError as e:
            result = {"ok": False, "status": "error",
                      "error": "Invalid arguments", "details": e.errors(include_url=False)}
        else:
            try:
                async with SessionLocal() as db, db.begin():
                    result = await t.handler(ctx, db, parsed)
            except Exception as e:  # noqa: BLE001 — the agent must get a spoken-friendly error
                log.exception("tool %s failed", name)
                result = {"ok": False, "status": "error", "error": str(e)}

    status = result.get("status", "ok")
    audit_status = status if status in ("blocked", "error") else "ok"
    async with SessionLocal() as db, db.begin():
        db.add(AuditEvent(session_id=ctx.session_id, actor_id=ctx.employee_id, tool=name,
                          input=_jsonable(args), result=_jsonable(result), status=audit_status))
    if ctx.emit:
        await ctx.emit({"type": "tool_result", "tool": name, "args": args, "result": result})
    return result


def _jsonable(v):
    import json

    return json.loads(json.dumps(v, default=str))
