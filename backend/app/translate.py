"""Screen text in Hindi and Marathi through Google Cloud Translation (v3).

The browser sends the English text it shows; we answer from memory, then from the
`translations` table, and only send what is new to Google, keeping the result. So each
phrase is translated once for everyone, and a page in Marathi costs nothing after the
first time anyone opens it.

Credentials: Application Default Credentials (Cloud Run's service account, needs
roles/cloudtranslate.user). On a developer machine without ADC we borrow the gcloud CLI's
token, so `gcloud auth login` is enough.
"""

import asyncio
import hashlib
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import SessionLocal
from app.glossary import GLOSSARY
from app.models import Translation

log = logging.getLogger(__name__)

LANGS = {"hi": "Hindi", "mr": "Marathi"}
MAX_TEXTS = 120
MAX_CHARS = 600
_memory: dict[tuple[str, str], str] = {}
_token: tuple[str, float] | None = None
_project: str | None = None
_lock = asyncio.Lock()


class TranslateUnavailable(RuntimeError):
    pass


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _credentials() -> tuple[str, str]:
    """(access token, project id), refreshed a few minutes before expiry."""
    global _token, _project
    if _token and _token[1] > time.time() + 300 and _project:
        return _token[0], _project
    s = get_settings()
    try:
        import google.auth
        import google.auth.transport.requests

        creds, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        creds.refresh(google.auth.transport.requests.Request())
        expiry = creds.expiry.timestamp() if creds.expiry else time.time() + 1800
        _token = (creds.token, expiry)
        _project = s.gcp_project or s.firebase_project_id or project
    except Exception as e:  # noqa: BLE001 — fall back to the gcloud CLI on a dev machine
        sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
        gcloud = shutil.which("gcloud") or shutil.which("gcloud.cmd") or (str(sdk) if sdk.exists() else None)
        if not gcloud:
            raise TranslateUnavailable("No Google credentials for translation.") from e
        out = subprocess.run([gcloud, "auth", "print-access-token"], capture_output=True, text=True, timeout=30)
        if out.returncode != 0 or not out.stdout.strip():
            raise TranslateUnavailable("No Google credentials for translation.") from e
        _token = (out.stdout.strip(), time.time() + 1800)
        _project = s.gcp_project or s.firebase_project_id
    if not _project:
        raise TranslateUnavailable("Set GCP_PROJECT for translation.")
    return _token[0], _project


async def _google(texts: list[str], lang: str) -> list[str]:
    token, project = await asyncio.to_thread(_credentials)
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            f"https://translation.googleapis.com/v3/projects/{project}:translateText",
            headers={"Authorization": f"Bearer {token}", "x-goog-user-project": project},
            json={"contents": texts, "sourceLanguageCode": "en", "targetLanguageCode": lang, "mimeType": "text/plain"},
        )
    if r.status_code != 200:
        raise TranslateUnavailable(f"Google Translation answered {r.status_code}: {r.text[:200]}")
    return [t["translatedText"] for t in r.json()["translations"]]


async def translate(texts: list[str], lang: str, *, allow_new: bool = True) -> list[str | None]:
    """Translations in the same order. None where a text isn't known and can't be fetched now."""
    if lang not in LANGS:
        raise ValueError("unsupported language")
    fixed = GLOSSARY[lang]
    out: list[str | None] = [fixed.get(t) or _memory.get((lang, t)) for t in texts]
    missing = sorted({t for t, o in zip(texts, out) if o is None})
    if missing:
        async with SessionLocal() as db:
            rows = (await db.execute(select(Translation.source, Translation.text).where(
                Translation.lang == lang, Translation.source_hash.in_([_key(t) for t in missing])))).all()
        for src, text in rows:
            _memory[(lang, src)] = text
        missing = [t for t in missing if (lang, t) not in _memory]

    if missing and allow_new and get_settings().translate_enabled:
        async with _lock:  # one call at a time keeps bursts from opening many requests
            missing = [t for t in missing if (lang, t) not in _memory]
            for i in range(0, len(missing), 100):
                chunk = missing[i:i + 100]
                try:
                    done = await _google(chunk, lang)
                except TranslateUnavailable as e:
                    log.warning("translation unavailable: %s", e)
                    break
                async with SessionLocal() as db, db.begin():
                    await db.execute(insert(Translation).values([
                        {"lang": lang, "source_hash": _key(src), "source": src, "text": dst}
                        for src, dst in zip(chunk, done)]).on_conflict_do_nothing())
                for src, dst in zip(chunk, done):
                    _memory[(lang, src)] = dst

    return [fixed.get(t) or _memory.get((lang, t)) for t in texts]
