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
    gemini_vision_fallbacks: str = "gemini-2.5-flash,gemini-3.8-flash"
    # A model per kind of job (comma lists, tried in order; see app/llm.py).
    # lite: cheap text jobs (conversation notes). Empty vision = the two settings above.
    gemini_models_lite: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.5-flash"
    gemini_models_vision: str = ""
    # camera: counts and damage while the worker holds the phone up. Fast models first (about
    # 1-3 s); gemini-3.5-flash only as a spare, it can take 20 s or more on one photo.
    gemini_models_camera: str = "gemini-2.5-flash,gemini-3.5-flash-lite,gemini-3.5-flash"
    # reason: reorder planning; the strongest flash first (slower, thinks more).
    gemini_models_reason: str = "gemini-3.8-flash,gemini-3.5-flash"
    # Embeddings for SOP search.
    gemini_embedding_model: str = "gemini-embedding-001"

    # Where uploaded bill photos are stored (Cloud Storage on Day 3).
    upload_dir: str = "uploads"

    database_url: str = "postgresql+asyncpg://kaam:kaam@localhost:5433/kaamai"
    redis_url: str = "redis://localhost:6380/0"
    # Share live desk events and approvals with the other instances over Redis pub/sub.
    event_bus_enabled: bool = True
    # Database connections per instance: pool + overflow + 3 for memory, times max instances,
    # must stay under Cloud SQL's limit (db-g1-small: 50). 9 x 5 instances = 45.
    db_pool_size: int = 4
    db_max_overflow: int = 2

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
    # The platform admin page (/admin): only whoever holds this key. Empty turns the page off.
    # Set a long random value (Secret Manager: kaamai-admin-key).
    admin_key: str = ""
    admin_token_hours: int = 8
    firebase_project_id: str = ""
    # Firebase web app config, handed to the browser at runtime (public values, not secrets).
    firebase_api_key: str = ""
    firebase_auth_domain: str = ""
    firebase_app_id: str = ""
    # Google Cloud Translation for the screens (Hindi, Marathi). Project: this, else the
    # Firebase project, else the one Application Default Credentials belong to.
    gcp_project: str = ""
    translate_enabled: bool = True

    # AI credits per store (app/credits.py). A new store gets a free trial that expires;
    # each AI action costs a fixed number of credits; below the grace floor AI pauses.
    credit_trial: int = 500
    credit_trial_days: int = 14
    credit_grace: int = -50  # AI pauses once the balance is at or below this
    credit_low: int = 50     # the desk warns below this
    credit_prices: dict[str, int] = {
        "voice_turn": 1, "camera_count": 2, "damage_photo": 2, "bill_scan": 2,
        "register_page": 1, "reorder_plan": 5,
    }


@lru_cache
def get_settings() -> Settings:
    return Settings()
