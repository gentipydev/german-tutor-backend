"""Server settings, read from the environment or `.env` (never committed)."""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.learners.schemas import CefrLevel

_BEGINNERS = [CefrLevel.A0, CefrLevel.A1, CefrLevel.A2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr
    live_endpoint: str = "wss://api.openai.com/v1/live/sessions"
    live_model: str = "gpt-live-1.1"
    live_voice: str = "cedar"
    live_voices: Annotated[list[str], NoDecode] = []
    # How long GPT-Live waits before its spoken "Moment…" when it hands a task
    # to the backend (`delegation.acknowledgement_delay_ms`, 0–800). An answer
    # that comes sooner cancels it. Empty: left out of session.start.
    live_ack_delay_ms: int | None = Field(700, ge=0, le=800)
    # A file for everything GPT-Live sends (app/live/debug_log.py), relative
    # to the backend's folder. Unset: nothing is written.
    live_debug_log: str | None = None
    # With it: also keep what each side said, as WAV files beside it.
    live_debug_audio: bool = False
    supabase_url: str
    database_url: SecretStr
    # The connection pool. DATABASE_URL is Supabase's session pooler, which
    # gives each of our connections its own Postgres connection and caps them
    # at the project's pool size (15 by default on Nano/Micro): 5 + 5 stays
    # well inside it, with room for scripts. A request waits at most
    # `db_pool_timeout` s for a connection, then answers 503.
    db_pool_size: int = Field(5, ge=1, le=15)
    db_max_overflow: int = Field(5, ge=0, le=15)
    db_pool_timeout: float = Field(10.0, gt=0)
    # Connections older than this are replaced (the pooler or Postgres may drop
    # long-idle ones; pre-ping catches the rest).
    db_pool_recycle: int = Field(1800, ge=60)
    # The longest one statement may run.
    db_command_timeout: float = Field(15.0, gt=0)
    # Nico's Brain (app/brain/): memory between sessions, live analysis and the
    # review after each session. Off, every delegation still gets an answer.
    brain_enabled: bool = False
    # Rare silent notes to Nico about recurring mistakes, during the session.
    brain_whispers: bool = False
    # tutor.correction / tutor.word events to the app (it ignores them today).
    brain_app_events: bool = True
    brain_model: str = "gpt-6-luna"
    brain_review_model: str = "gpt-6-sol"
    # The course (Themen as a course, 2026-12-17). The levels whose learners
    # get it in the app, and the levels whose live calls are limited: comma
    # lists ("A0,A1,A2"), told to the app with GET /v1/bootstrap. Empty:
    # nobody, and the app is for everyone what it was before the course (the
    # way back without a release).
    course_levels: Annotated[list[CefrLevel], NoDecode] = _BEGINNERS
    call_limit_levels: Annotated[list[CefrLevel], NoDecode] = _BEGINNERS

    @field_validator("live_voices", mode="before")
    @classmethod
    def _split_voices(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("course_levels", "call_limit_levels", mode="before")
    @classmethod
    def _split_levels(cls, v: object) -> object:
        if isinstance(v, str):
            return list(dict.fromkeys(s.strip().upper() for s in v.split(",") if s.strip()))
        return v

    @field_validator("live_ack_delay_ms", mode="before")
    @classmethod
    def _empty_is_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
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
