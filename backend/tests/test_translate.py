"""Screen text in Hindi / Marathi: glossary first, then the saved translations, then Google once."""

import httpx
import pytest

from app import translate
from app.main import app


@pytest.fixture
async def fake_google(monkeypatch):
    from sqlalchemy import delete

    from app.db import SessionLocal
    from app.models import Translation

    async with SessionLocal() as db, db.begin():  # the seed keeps translations; start clean here
        await db.execute(delete(Translation))
    calls: list[list[str]] = []

    async def google(texts, lang):
        calls.append(list(texts))
        return [f"[{lang}] {t}" for t in texts]

    monkeypatch.setattr(translate, "_google", google)
    translate._memory.clear()
    return calls


@pytest.fixture
async def anon():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_glossary_beats_google_for_short_labels(fake_google, api):
    r = (await api.post("/api/translate", json={"lang": "hi", "texts": ["Store", "PIN", "Nothing to approve today."]})).json()
    assert r["translations"][:2] == ["दुकान", "पिन"]
    assert r["translations"][2] == "[hi] Nothing to approve today."
    assert fake_google == [["Nothing to approve today."]]


async def test_each_phrase_goes_to_google_once(fake_google, api):
    await api.post("/api/translate", json={"lang": "mr", "texts": ["Latest money in"]})
    translate._memory.clear()  # a fresh server reads it back from the database
    r = (await api.post("/api/translate", json={"lang": "mr", "texts": ["Latest money in"]})).json()
    assert r["translations"] == ["[mr] Latest money in"] and len(fake_google) == 1


async def test_signed_out_pages_get_a_small_budget(fake_google, anon, monkeypatch):
    from app.api import routes

    monkeypatch.setattr(routes, "_ANON_BUDGET", 30)
    routes._anon_spent.clear()
    first = (await anon.post("/api/translate", json={"lang": "hi", "texts": ["Short new phrase"]})).json()
    second = (await anon.post("/api/translate", json={"lang": "hi", "texts": ["Another new phrase here"]})).json()
    assert first["translations"] == ["[hi] Short new phrase"] and second["translations"] == [None]
    # Already translated text is always free.
    again = (await anon.post("/api/translate", json={"lang": "hi", "texts": ["Short new phrase", "Sign in"]})).json()
    assert again["translations"] == ["[hi] Short new phrase", "साइन इन करें"]


async def test_only_hindi_and_marathi(api):
    assert (await api.post("/api/translate", json={"lang": "fr", "texts": ["Hi"]})).status_code == 422
