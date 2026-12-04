from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_voice: str = "Kore"
    # Voice latency knobs. Thinking adds delay before speaking; tool use needs little of it.
    gemini_live_thinking: str = "minimal"     # minimal | low | medium | high | "" (model default)
    # Hands-free: how long a pause ends the employee's turn. Hold-to-talk ends it on release.
    voice_silence_ms: int = 600
    # How readily Gemini decides the worker started talking: "high" (default) catches soft
    # speech; "low" ignores more background noise on a loud dock. "" = model default.
    voice_start_sensitivity: str = ""
    # A dropped voice connection reconnects into the same conversation within this many minutes.
    live_resume_minutes: int = 30
    # Keep conversation memory (LangGraph checkpoints in Postgres) and brief the agent from it.
    memory_enabled: bool = True
    # Reads bill photos (structured output).
    gemini_vision_model: str = "gemini-3.5-flash"
    # Tried in order if the main model is overloaded (503) or rate-limited (429).
    gemini_vision_fallbacks: str = "gemini-3.8-flash,gemini-2.5-flash"
    # Embeddings for SOP search.
    gemini_embedding_model: str = "gemini-embedding-001"

    # Where uploaded bill photos are stored (Cloud Storage on Day 3).
    upload_dir: str = "uploads"

    database_url: str = "postgresql+asyncpg://kaam:kaam@localhost:5433/kaamai"
    redis_url: str = "redis://localhost:6380/0"

    # When true, confirm_action only commits if the employee's latest spoken
    # turn (from the live transcript) is an affirmative like "haan" / "yes".
    strict_confirm: bool = True

    # Warehouse location used for picking when none is given.
    default_location: str = "MAIN"

    cors_origins: str = "http://localhost:5173"

    # Sign-in. "simple" = login ID + PIN; "firebase" = Firebase Auth (email/password, Google);
    # "both" = either (Firebase accounts plus PINs for shared floor phones).
    auth_mode: str = "simple"
    # Signs simple-mode tokens. Set a long random value in .env / Secret Manager.
    auth_secret: str = "dev-only-change-me"
    token_hours: int = 12  # one shift
    firebase_project_id: str = ""
    # Firebase web app config, handed to the browser at runtime (public values, not secrets).
    firebase_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_app_id: str = ""
    # Google Cloud Translation for the screens (Hindi, Marathi). Project: this, else the
    # Firebase project, else the one Application Default Credentials belong to.
    gcp_project: str = ""
    translate_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
