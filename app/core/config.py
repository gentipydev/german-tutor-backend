"""Server settings, read from the environment or `.env` (never committed)."""

from functools import lru_cache
from typing import Annotated
from uuid import UUID

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.learners.schemas import CefrLevel

_BEGINNERS = [CefrLevel.A0, CefrLevel.A1, CefrLevel.A2]
_EVERY_LEVEL = list(CefrLevel)
# The newer features (app/core/features.py) that are built. One that is finished gets its
# name in here, and with it it is on for everyone.
_EVERY_FEATURE = ["appointments", "chat", "check_in", "facts", "help", "invitation",
                  "letters", "level", "reminder", "table"]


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
    # Say it again (app/say_again/): the tutor's own voice reads the learner's
    # corrected sentences after a conversation (one short GPT-Live session,
    # only when an app asks), and what listens to each clip before it counts.
    # Off: there are none to say (until 2026-12-28 the phone's own voice read
    # them, and in an older app it still does).
    say_again_voice: bool = True
    transcribe_model: str = "gpt-transcribe"
    # The course (Themen as a course, 2026-12-17). The levels whose learners
    # get it in the app, and the levels whose live calls are limited: comma
    # lists ("A0,A1,A2"), told to the app with GET /v1/bootstrap. Empty:
    # nobody, and the app is for everyone what it was before the course (the
    # way back without a release).
    course_levels: Annotated[list[CefrLevel], NoDecode] = _BEGINNERS
    # The levels whose course only the accounts in ADMIN_USER_IDS have yet: a new one is
    # looked at here before everybody gets it (app/core/course.py). Empty: none.
    course_levels_early: Annotated[list[CefrLevel], NoDecode] = []
    # Since 2026-12-18 every level's calls have limits: each learner's 10
    # minutes are the app's offer ("deine Minuten mit Emma"), a day's at
    # first, a week's since 2026-12-22.
    call_limit_levels: Annotated[list[CefrLevel], NoDecode] = _EVERY_LEVEL
    # The limits of those levels' calls (phase 3): live seconds a learner
    # without a paid plan may use a week (from Monday 00:00 in their timezone,
    # UTC without one), counted over every call (app/sessions/allowance.py);
    # a Sprechzeit's length by level ("A0=180,A1=240,A2=300"; a level not
    # named gets MISSION_SECONDS_OTHER); a free conversation's longest; and
    # the idle guard (up to A2 the tutor makes his question easier after
    # IDLE_HELP_SECONDS without a word from the learner, 0: never; he asks once
    # whether they are there after IDLE_ASK_SECONDS; the call ends after
    # IDLE_END_SECONDS). A call
    # is closed warmly CALL_CLOSING_SECONDS before its end, and none starts
    # with less than MIN_CALL_SECONDS left of the week.
    free_weekly_live_seconds: int = Field(600, ge=0)
    mission_seconds: Annotated[dict[CefrLevel, int], NoDecode] = {
        CefrLevel.A0: 180, CefrLevel.A1: 240, CefrLevel.A2: 300}
    mission_seconds_other: int = Field(300, ge=30)
    free_call_seconds: int = Field(900, ge=30)
    idle_help_seconds: float = Field(14.0, ge=0)
    idle_ask_seconds: float = Field(30.0, gt=0)
    idle_end_seconds: float = Field(75.0, gt=0)
    call_closing_seconds: float = Field(20.0, ge=0)
    min_call_seconds: int = Field(45, ge=0)
    # How long a call waits for a phone that lost its connection
    # (app/live/line.py); 0: it ends with the connection.
    resume_within_seconds: float = Field(30.0, ge=0)
    # After how many days what was said in a conversation is forgotten
    # (app/sessions/forget.py); its recap, corrections and words stay. Empty:
    # it is kept until the account is deleted.
    keep_transcripts_days: int | None = Field(None, ge=1)
    # The piece catalog (app/pieces/, 2026-12-18). How often the backend
    # checks pieces that are new or changed (seconds; 0: never, then only
    # scripts/pieces.py check does). Who may validate and preview drafts
    # through the API: Supabase user ids, a comma list. And the licence
    # families a piece from outside may be published under (a comma list;
    # empty: the catalog's own default, catalog/common.json).
    pieces_check_seconds: float = Field(60.0, ge=0)
    admin_user_ids: Annotated[list[UUID], NoDecode] = []
    allowed_licences: Annotated[list[str], NoDecode] = []
    # The newer features that are on (app/core/features.py), by name, a comma list. Every
    # learner has the same ones: all that are built, unless this names fewer.
    features: Annotated[list[str], NoDecode] = _EVERY_FEATURE
    # The settings of the features built next, each under its own line:
    # Help in a call (app/brain/help_extra.py).
    # Text talk and the exam letter (app/chat/, app/letters/).
    # How many messages a learner may write a day, who answers them, and after how
    # many hours without one a written conversation is over and gets its review.
    chat_daily_messages: int = Field(100, ge=1)
    chat_model: str = "gpt-6-luna"
    chat_quiet_hours: float = Field(3.0, gt=0)
    # How many letters a learner has for nothing, and who marks them.
    letters_free: int = Field(1, ge=0)
    letters_model: str = "gpt-6-sol"
    # Appointments and facts (app/appointments/, app/facts/).
    # The speaking exams (app/exam/).
    # Our own numbers, and what is bought (app/numbers/, app/shop/).
    # The sound of what a learner said (app/hearing/).
    # Watching a call while it runs (app/watch/): /watch in a browser, with this
    # key. Without it nothing is watched, and the page isn't there.
    watch_key: SecretStr | None = None
    # Whose calls: those of ADMIN_USER_IDS, or everybody's.
    watch_everyone: bool = False
    # A folder that keeps them, with both voices (WATCH_AUDIO); without one, the
    # last 20 stay in the server's memory.
    watch_dir: str | None = None
    watch_audio: bool = True
    # A small model's opinion on every answer of the tutor's (about 1.5 cents for
    # ten minutes). It can be switched on the page as well.
    watch_judge: bool = False
    # What this server is called on the page.
    watch_name: str = "the server"

    @field_validator("live_voices", mode="before")
    @classmethod
    def _split_voices(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("admin_user_ids", "allowed_licences", "features", mode="before")
    @classmethod
    def _split_list(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("course_levels", "course_levels_early", "call_limit_levels",
                     mode="before")
    @classmethod
    def _split_levels(cls, v: object) -> object:
        if isinstance(v, str):
            return list(dict.fromkeys(s.strip().upper() for s in v.split(",") if s.strip()))
        return v

    @field_validator("mission_seconds", mode="before")
    @classmethod
    def _split_seconds(cls, v: object) -> object:
        if isinstance(v, str):  # "A0=180,A1=240"
            pairs = (p.split("=", 1) for p in v.split(",") if p.strip())
            return {k.strip().upper(): int(n) for k, n in pairs}
        return v

    @field_validator("mission_seconds")
    @classmethod
    def _positive(cls, v: dict) -> dict:
        if any(n < 30 for n in v.values()):
            raise ValueError("a Sprechzeit lasts at least 30 seconds")
        return v

    @field_validator("live_ack_delay_ms", "keep_transcripts_days", "watch_key", "watch_dir",
                     mode="before")
    @classmethod
    def _empty_is_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("supabase_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    def mission_seconds_for(self, level: CefrLevel) -> int:
        return self.mission_seconds.get(level, self.mission_seconds_other)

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
