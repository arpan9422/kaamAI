"""One place for Gemini text and photo calls, with a model per kind of job.

Tiers (each a list of models, tried in order; set in config / env):
- lite:   cheap, quick text jobs (conversation notes).
- vision: reading photos (bills, registers).
- camera: a quick look while someone holds the phone up (counts, damage): fast models first.
- reason: planning that weighs many numbers (reorder).

A model that answers 429 (quota) is left alone for a while, so later calls don't spend a
minute finding that out again. Live voice uses its own model (`gemini_live_model`)."""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Literal

from google import genai
from google.genai import types

from app.config import get_settings

log = logging.getLogger(__name__)

Tier = Literal["lite", "vision", "camera", "reason"]
COOL_SECONDS = 600
_cooling: dict[str, float] = {}  # model (or model:search) -> until
_client: genai.Client | None = None


class LLMUnavailable(RuntimeError):
    pass


@dataclass
class Answer:
    text: str
    model: str
    response: Any


def _split(value: str) -> list[str]:
    return [m.strip() for m in (value or "").split(",") if m.strip()]


def models_for(tier: Tier) -> list[str]:
    s = get_settings()
    vision = _split(s.gemini_models_vision) or [s.gemini_vision_model, *_split(s.gemini_vision_fallbacks)]
    chosen = {"lite": _split(s.gemini_models_lite), "vision": vision, "camera": _split(s.gemini_models_camera),
              "reason": _split(s.gemini_models_reason)}[tier]
    return chosen or vision


def client() -> genai.Client:
    global _client
    s = get_settings()
    if not s.gemini_api_key:
        raise LLMUnavailable("GEMINI_API_KEY is not set.")
    if _client is None:
        _client = genai.Client(api_key=s.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta"))
    return _client


def _key(model: str, tools) -> str:
    return f"{model}:tools" if tools else model


def cooling(model: str, tools=None) -> bool:
    return time.time() < _cooling.get(_key(model, tools), 0)


def ready_models(tier: Tier, tools=None) -> list[str]:
    """The tier's models that are not cooling down after a quota error."""
    return [m for m in models_for(tier) if not cooling(m, tools)]


def _config(model: str, schema: dict | None, tools, temperature: float,
            thinking: str | None = None) -> types.GenerateContentConfig:
    extra: dict = {}
    if schema:
        extra.update(response_mime_type="application/json", response_json_schema=schema)
    if thinking and model.startswith("gemini-3"):
        # Gemini 3 thinks at length by default (about 20 s on one photo); "low" keeps a camera look quick.
        extra["thinking_config"] = types.ThinkingConfig(thinking_level=thinking)
    return types.GenerateContentConfig(temperature=temperature, tools=tools, **extra)


async def call(model: str, contents: list, *, schema: dict | None = None, tools=None,
               temperature: float = 0.0, timeout: float = 60, thinking: str | None = None) -> Answer:
    """One model, no fallback. A 429 puts the model in the cooling list."""
    try:
        resp = await asyncio.wait_for(
            client().aio.models.generate_content(model=model, contents=contents,
                                                 config=_config(model, schema, tools, temperature, thinking)),
            timeout=timeout)
    except Exception as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            _cooling[_key(model, tools)] = time.time() + COOL_SECONDS
        raise
    return Answer(text=(resp.text or "").strip(), model=model, response=resp)


async def generate(tier: Tier, contents: list, *, schema: dict | None = None, tools=None,
                   temperature: float = 0.0, timeout: float = 60, skip_cooling: bool = False,
                   thinking: str | None = None) -> Answer:
    """Ask the tier's models in order until one answers.

    Models cooling down after a 429 are skipped while others remain; with skip_cooling the
    call gives up instead of trying them (e.g. search grounding that is out of quota)."""
    models = models_for(tier)
    ready = [m for m in models if not cooling(m, tools)]
    if not ready and skip_cooling:
        raise LLMUnavailable("Every model for this job is out of quota for a few minutes.")
    last: Exception | None = None
    for model in ready or models:
        try:
            answer = await call(model, contents, schema=schema, tools=tools, temperature=temperature,
                                timeout=timeout, thinking=thinking)
            log.info("llm: %s answered by %s", tier, model)
            return answer
        except Exception as e:  # noqa: BLE001 — busy, over quota or unsupported: try the next one
            last = e
            log.warning("llm: %s via %s failed: %s", tier, model, (str(e) or type(e).__name__)[:160])
    raise LLMUnavailable(str(last))


async def generate_many(tier: Tier, contents: list, n: int = 2, *, deadline: float | None = None,
                        grace: float | None = None, **kw) -> list[Answer]:
    """The same question to n different models at once (to cross-check an answer).

    A model that fails hands its turn to the next unused model of the tier. Returns those
    that answered, in tier order; fewer than n if models are busy. `deadline` (seconds)
    stops the wait; `grace` waits only that long after the first answer for the rest, so
    one slow model can't hold up a reply someone is standing there waiting for."""
    order = ready_models(tier, kw.get("tools")) or models_for(tier)[:1]
    spare = list(order[n:])

    async def turn(model: str) -> Answer | None:
        while True:
            try:
                return await call(model, contents, **kw)
            except Exception as e:  # noqa: BLE001 — busy, over quota or too slow: hand over
                log.warning("llm: %s via %s failed: %s", tier, model, (str(e) or type(e).__name__)[:160])
                if not spare:
                    return None
                model = spare.pop(0)

    loop = asyncio.get_running_loop()
    end = loop.time() + deadline if deadline else None
    first: float | None = None
    answers: list[Answer] = []
    pending = {asyncio.create_task(turn(m)) for m in order[:n]}
    try:
        while pending:
            limits = [t for t in (end, first + grace if first is not None and grace is not None else None) if t]
            wait = max(0.0, min(limits) - loop.time()) if limits else None
            done, pending = await asyncio.wait(pending, timeout=wait, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                break
            for t in done:
                if (a := t.result()) is not None:
                    answers.append(a)
                    first = loop.time() if first is None else first
    finally:
        for t in pending:
            t.cancel()
    if pending:
        log.warning("llm: %s stopped waiting for %d slow model(s)", tier, len(pending))
    rank = {m: i for i, m in enumerate(models_for(tier))}
    return sorted(answers, key=lambda a: rank.get(a.model, len(rank)))
