"""Server settings, read from the environment or `.env` (never committed)."""

from functools import lru_cache
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr
    live_endpoint: str = "wss://api.openai.com/v1/live/sessions"
    live_model: str = "gpt-live-1"
    live_voice: str = "cedar"
    live_voices: Annotated[list[str], NoDecode] = []
    # A file for everything GPT-Live sends (app/live/debug_log.py), relative
    # to the backend's folder. Unset: nothing is written.
    live_debug_log: str | None = None
    # With it: also keep what each side said, as WAV files beside it.
    live_debug_audio: bool = False
    supabase_url: str
    database_url: SecretStr

    @field_validator("live_voices", mode="before")
    @classmethod
    def _split_voices(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("supabase_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def allowed_voices(self) -> list[str]:
        return self.live_voices or [self.live_voice]

    @property
    def auth_issuer(self) -> str:
        return f"{self.supabase_url}/auth/v1"

    @property
    def async_database_url(self) -> str:
        url = self.database_url.get_secret_value()
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+asyncpg://" + url.removeprefix(prefix)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
