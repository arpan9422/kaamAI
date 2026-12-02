from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_voice: str = "Kore"

    database_url: str = "postgresql+asyncpg://kaam:kaam@localhost:5433/kaamai"
    redis_url: str = "redis://localhost:6380/0"

    # When true, confirm_action only commits if the employee's latest spoken
    # turn (from the live transcript) is an affirmative like "haan" / "yes".
    strict_confirm: bool = True

    # Warehouse location used for picking when none is given.
    default_location: str = "MAIN"

    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
