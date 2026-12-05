"""One place for Gemini text and photo calls, with a model per kind of job.

Tiers (each a list of models, tried in order; set in config / env):
- lite:   cheap, quick text jobs (conversation notes).
- vision: reading photos (bills, registers, camera counts and damage).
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

Tier = Literal["lite", "vision", "reason"]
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
    chosen = {"lite": _split(s.gemini_models_lite), "vision": vision, "reason": _split(s.gemini_models_reason)}[tier]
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


def _config(schema: dict | None, tools, temperature: float) -> types.GenerateContentConfig:
    if schema:
        return types.GenerateContentConfig(response_mime_type="application/json", response_json_schema=schema,
                                           temperature=temperature, tools=tools)
    return types.GenerateContentConfig(temperature=temperature, tools=tools)


async def call(model: str, contents: list, *, schema: dict | None = None, tools=None,
               temperature: float = 0.0, timeout: float = 60) -> Answer:
    """One model, no fallback. A 429 puts the model in the cooling list."""
    try:
        resp = await asyncio.wait_for(
            client().aio.models.generate_content(model=model, contents=contents,
                                                 config=_config(schema, tools, temperature)),
            timeout=timeout)
    except Exception as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            _cooling[_key(model, tools)] = time.time() + COOL_SECONDS
        raise
    return Answer(text=(resp.text or "").strip(), model=model, response=resp)


async def generate(tier: Tier, contents: list, *, schema: dict | None = None, tools=None,
                   temperature: float = 0.0, timeout: float = 60, skip_cooling: bool = False) -> Answer:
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
                                timeout=timeout)
            log.info("llm: %s answered by %s", tier, model)
            return answer
        except Exception as e:  # noqa: BLE001 — busy, over quota or unsupported: try the next one
            last = e
            log.warning("llm: %s via %s failed: %s", tier, model, (str(e) or type(e).__name__)[:160])
    raise LLMUnavailable(str(last))


async def generate_many(tier: Tier, contents: list, n: int = 2, **kw) -> list[Answer]:
    """The same question to n different models at once (to cross-check an answer).
    Returns those that answered, in tier order; fewer than n if models are busy."""
    models = ready_models(tier, kw.get("tools"))[:n] or models_for(tier)[:1]
    results = await asyncio.gather(*(call(m, contents, **kw) for m in models), return_exceptions=True)
    answers = [r for r in results if isinstance(r, Answer)]
    for m, r in zip(models, results, strict=True):
        if not isinstance(r, Answer):
            log.warning("llm: %s via %s failed: %s", tier, m, str(r)[:160])
    return answers
