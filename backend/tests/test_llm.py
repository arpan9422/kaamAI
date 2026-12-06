"""A model per job: tiers, fallback in order, and leaving a model alone after a quota error."""

from types import SimpleNamespace

import pytest

from app import llm
from app.config import get_settings


class FakeModels:
    def __init__(self, behaviour: dict):
        self.behaviour, self.asked = behaviour, []

    async def generate_content(self, model, contents, config):
        self.asked.append(model)
        b = self.behaviour.get(model, "ok")
        if isinstance(b, Exception):
            raise b
        return SimpleNamespace(text=f"answer from {model}", candidates=[])


@pytest.fixture
def fake(monkeypatch):
    def install(behaviour: dict):
        models = FakeModels(behaviour)
        monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(aio=SimpleNamespace(models=models)))
        return models
    s = get_settings()
    monkeypatch.setattr(s, "gemini_models_lite", "lite-1,lite-2")
    monkeypatch.setattr(s, "gemini_models_reason", "big,small")
    monkeypatch.setattr(s, "gemini_models_vision", "")
    monkeypatch.setattr(s, "gemini_vision_model", "eye-1")
    monkeypatch.setattr(s, "gemini_vision_fallbacks", "eye-2")
    llm._cooling.clear()
    yield install
    llm._cooling.clear()


def test_each_job_has_its_own_models(fake):
    assert llm.models_for("lite") == ["lite-1", "lite-2"]
    assert llm.models_for("reason") == ["big", "small"]
    assert llm.models_for("vision") == ["eye-1", "eye-2"]  # from the older two settings


async def test_busy_model_falls_through_to_the_next(fake):
    m = fake({"big": RuntimeError("503 UNAVAILABLE")})
    a = await llm.generate("reason", ["q"])
    assert a.model == "small" and m.asked == ["big", "small"]


async def test_quota_error_leaves_the_model_alone_for_a_while(fake):
    m = fake({"lite-1": RuntimeError("429 RESOURCE_EXHAUSTED")})
    await llm.generate("lite", ["q"])
    await llm.generate("lite", ["q"])
    assert m.asked == ["lite-1", "lite-2", "lite-2"]


async def test_search_out_of_quota_is_skipped_not_retried(fake):
    search = ["search-tool"]
    fake({"big": RuntimeError("429"), "small": RuntimeError("429")})
    with pytest.raises(llm.LLMUnavailable):
        await llm.generate("reason", ["q"], tools=search)
    m = fake({})
    with pytest.raises(llm.LLMUnavailable):
        await llm.generate("reason", ["q"], tools=search, skip_cooling=True)
    assert m.asked == []
    assert (await llm.generate("reason", ["q"])).model == "big"  # without search the model is fine


async def test_cross_check_asks_two_models_at_once(fake):
    m = fake({})
    answers = await llm.generate_many("vision", ["photo"], n=2)
    assert [a.model for a in answers] == ["eye-1", "eye-2"] and sorted(m.asked) == ["eye-1", "eye-2"]


async def test_cross_check_with_one_model_down_still_answers(fake):
    fake({"eye-2": RuntimeError("503")})
    answers = await llm.generate_many("vision", ["photo"], n=2)
    assert [a.model for a in answers] == ["eye-1"]


async def test_busy_model_hands_its_turn_to_a_spare(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_vision_fallbacks", "eye-2,eye-3")
    m = fake({"eye-1": RuntimeError("503 UNAVAILABLE")})
    answers = await llm.generate_many("vision", ["photo"], n=2)
    assert [a.model for a in answers] == ["eye-2", "eye-3"] and "eye-1" in m.asked


async def test_slow_second_look_does_not_hold_up_the_answer(fake, monkeypatch):
    import asyncio
    import time

    models = fake({})
    plain = models.generate_content

    async def slow(model, contents, config):
        if model == "eye-2":
            await asyncio.sleep(30)
        return await plain(model, contents, config)

    models.generate_content = slow
    t = time.perf_counter()
    answers = await llm.generate_many("vision", ["photo"], n=2, grace=0.2, deadline=5)
    assert [a.model for a in answers] == ["eye-1"] and time.perf_counter() - t < 2


def test_camera_looks_think_briefly_only_on_gemini_3():
    assert llm._config("gemini-3.5-flash", None, None, 0, "low").thinking_config.thinking_level.value.lower() == "low"
    assert llm._config("gemini-2.5-flash", None, None, 0, "low").thinking_config is None
