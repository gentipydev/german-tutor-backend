"""The learner's profile: who they are, their level and goals, and how they
like to be taught. Stored in `public.learners`. `preferences` is a single
JSONB column validated here, so adding a preference needs no migration.

Vocabulary, grammar and recurring mistakes come later, with the
post-session analyzer that fills them in."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from functools import cache
from typing import Annotated, Any, Literal, Self
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    ValidatorFunctionWrapHandler,
    computed_field,
    field_validator,
    model_validator,
)

from app.tutor.registry import NICO, Tutor, TutorId, tutor_named


class CefrLevel(StrEnum):
    # Not a CEFR level: a complete beginner, as onboarding's "A0 · Ganz neu".
    A0 = "A0"
    A1 = "A1"
    A2 = "A2"
    B1 = "B1"
    B2 = "B2"
    C1 = "C1"
    C2 = "C2"


def next_level(level: CefrLevel) -> CefrLevel | None:
    levels = list(CefrLevel)
    return next(iter(levels[levels.index(level) + 1:]), None)


class LevelSource(StrEnum):
    """Where `level` came from, so a better source can overrule a weaker one."""

    DEFAULT = "default"
    SELF_REPORTED = "self_reported"
    PLACEMENT = "placement"
    TUTOR = "tutor"
    # The course's level check, passed, and the next level accepted.
    COURSE = "course"


class Goal(StrEnum):
    TRAVEL = "travel"
    EXAM = "exam"
    WORK = "work"
    RELOCATION = "relocation"
    STUDY = "study"
    FAMILY = "family"
    CULTURE = "culture"
    DAILY_LIFE = "daily_life"
    CURIOSITY = "curiosity"


class Exam(StrEnum):
    # The Deutsch-Test für Zuwanderer, at the end of the integration course.
    DTZ = "dtz"
    GOETHE = "goethe"
    TELC = "telc"
    TESTDAF = "testdaf"
    OESD = "oesd"
    DSH = "dsh"
    OTHER = "other"


class Pace(StrEnum):
    SLOW = "slow"
    NORMAL = "normal"
    NATURAL = "natural"


class ExplanationAmount(StrEnum):
    GERMAN_ONLY = "german_only"
    WHEN_STUCK = "when_stuck"
    OFTEN = "often"


class Corrections(StrEnum):
    LIGHT = "light"
    NORMAL = "normal"
    THOROUGH = "thorough"


class Address(StrEnum):
    DU = "du"
    SIE = "sie"


class LearningStyle(StrEnum):
    """How they like to learn, as onboarding asks it ("Wie lernst du am
    liebsten?"). Each one adds a line to how the tutor teaches them."""

    FREE_SPEAKING = "free_speaking"
    EVERYDAY_SITUATIONS = "everyday_situations"
    GENTLE_CORRECTIONS = "gentle_corrections"
    CLEAR_EXPLANATIONS = "clear_explanations"
    VOCAB_IN_CONTEXT = "vocab_in_context"


LanguageCode = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}$")]
Topic = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=40)
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class PlacementStatus(StrEnum):
    """How the app's placement check ended."""

    DONE = "done"  # every card answered: `estimate` is Nico's guess
    DECLINED = "declined"  # "Lieber nicht" when he offered it
    STOPPED = "stopped"  # "Beenden" on the way


class PlacementOutcome(StrEnum):
    RIGHT = "right"
    WRONG = "wrong"
    UNSURE = "unsure"  # the "Weiß nicht" card


PlacementItem = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,40}$")]


class PlacementAnswer(BaseModel):
    """One card of the check: which item, how it went, how long it took."""

    model_config = ConfigDict(extra="ignore")

    item: PlacementItem
    outcome: PlacementOutcome
    ms: Annotated[int, Field(ge=0, le=600_000)]


class PlacementAnswerPatch(PlacementAnswer):
    model_config = ConfigDict(extra="forbid")


class Placement(BaseModel):
    """The app's short placement check after onboarding, offered once to
    A0–B1 learners and played from recordings (no live call). It never
    changes `level` (the user's decision, 2026-12-10): its estimate reaches
    the tutor as a hint, and the answers are kept to calibrate the items.
    Only the last one is kept; the server stamps `at`."""

    model_config = ConfigDict(extra="ignore")

    status: PlacementStatus
    estimate: CefrLevel | None = None
    # Their own level when they took it, so a hint is dropped once it changes.
    self_level: CefrLevel | None = None
    answers: Annotated[list[PlacementAnswer], Field(max_length=10)] = []
    version: Annotated[int, Field(ge=1, le=99)] = 1
    at: datetime | None = None

    @model_validator(mode="after")
    def _done_has_an_estimate(self) -> Self:
        if self.status == PlacementStatus.DONE and self.estimate is None:
            raise ValueError("a done placement needs its estimate")
        return self


class PlacementPatch(Placement):
    model_config = ConfigDict(extra="forbid")

    answers: Annotated[list[PlacementAnswerPatch], Field(max_length=10)] = []


class VoiceConsent(BaseModel):
    """Whether the learner's voice may go to OpenAI in a conversation, as the
    app asked them before the first one, and the settings since: to which
    wording (`version`), and when (`at`, the server's to say). The app starts
    no conversation without it. What they write has a yes of its own
    (`Preferences.writing_consent`)."""

    model_config = ConfigDict(extra="ignore")

    given: bool
    version: Annotated[int, Field(ge=1, le=99)]
    at: datetime | None = None


class VoiceConsentPatch(VoiceConsent):
    model_config = ConfigDict(extra="forbid")


class LevelStep(StrEnum):
    """Which way a suggested level lies."""

    UP = "up"
    DOWN = "down"
    BACK = "back"  # down again, to where they were before they tried a higher one


class LevelOffer(BaseModel):
    """Another level, suggested to them (app/level_offer/). It never changes by
    itself: the app asks, and the answer names the suggestion."""

    model_config = ConfigDict(frozen=True)

    kind: LevelStep
    level: CefrLevel  # the one they have
    to: CefrLevel
    # Since when they have it (in seconds; 0: always), and how often they have said
    # no to this step since. With them the name is another one once it is another
    # suggestion, and only then.
    since: Annotated[int, Field(ge=0, exclude=True)]
    noes: Annotated[int, Field(ge=0, exclude=True)]

    @computed_field
    @property
    def name(self) -> str:
        return f"{self.kind}-{self.level}-{self.to}-{self.since}-{self.noes}"

    @classmethod
    def named(cls, name: str) -> Self:
        """The one with that name; a ValueError if it is none."""
        parts = name.split("-")
        if len(parts) != 5:
            raise ValueError("not the name of a suggested level")
        return cls.model_validate(dict(zip(("kind", "level", "to", "since", "noes"), parts)))


class LevelNo(BaseModel):
    """One no to a suggested level."""

    up: bool
    at: datetime


class LevelAnswer(BaseModel):
    """What they said to the last level suggested to them. When, and what was
    before, is the server's to write."""

    model_config = ConfigDict(extra="ignore")

    offer: Annotated[str, StringConstraints(max_length=60)]
    taken: bool
    at: datetime | None = None
    noes: list[LevelNo] = []
    # Where they were before the last step up that they took: the way back.
    came_from: CefrLevel | None = None


class LevelAnswerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer: Annotated[str, StringConstraints(max_length=60)]
    taken: bool

    @field_validator("offer")
    @classmethod
    def _is_one(cls, v: str) -> str:
        return LevelOffer.named(v).name


class Preferences(BaseModel):
    """How they like to be taught. `None` everywhere means "automatic": a
    default chosen from their level, resolved by the `Learner` properties.
    Also the outcome of the app's placement check (`placement`), and what they
    said to their voice going to OpenAI (`voice_consent`)."""

    # Ignore stored keys a later version removed (writes use the patch).
    model_config = ConfigDict(extra="ignore")

    voice: str | None = None
    speaking_pace: Pace | None = None
    explanations_in: LanguageCode | None = None
    explanation_amount: ExplanationAmount | None = None
    corrections: Corrections | None = None
    address: Address | None = None
    # In the order they were picked.
    learning_styles: Annotated[
        list[LearningStyle], Field(max_length=len(LearningStyle))
    ] | None = None
    placement: Placement | None = None
    # Who teaches them; None is Nico, as for everyone before there was a choice
    # (and then it is left out of what the app reads, as before).
    tutor: TutorId | None = Field(None, exclude_if=lambda v: v is None)
    # None: not asked yet (left out of what the app reads, too).
    voice_consent: VoiceConsent | None = Field(None, exclude_if=lambda v: v is None)
    writing_consent: VoiceConsent | None = Field(None, exclude_if=lambda v: v is None)
    level_offer: LevelAnswer | None = Field(None, exclude_if=lambda v: v is None)

    @field_validator("learning_styles")
    @classmethod
    def _dedupe(cls, v: list | None) -> list | None:
        return list(dict.fromkeys(v)) if v is not None else None

    @field_validator("tutor", mode="before")
    @classmethod
    def _known_tutor(cls, v: object) -> object:
        """A stored tutor this server doesn't have (saved by a newer one)
        reads as none chosen, never as a learner who can't be read."""
        return v if v is None or tutor_named(str(v)) else None

    @field_validator("level_offer", mode="wrap")
    @classmethod
    def _readable(cls, v: object, read: ValidatorFunctionWrapHandler) -> object:
        """The same: what can't be read counts as nothing said."""
        try:
            return read(v)
        except ValidationError:
            return None


class PreferencesPatch(Preferences):
    """Only the keys sent change; an explicit `null` resets one to automatic."""

    model_config = ConfigDict(extra="forbid")

    placement: PlacementPatch | None = None
    tutor: TutorId | None = None
    voice_consent: VoiceConsentPatch | None = None
    writing_consent: VoiceConsentPatch | None = None
    level_offer: LevelAnswerPatch | None = None

    @field_validator("tutor", mode="before")
    @classmethod
    def _known_tutor(cls, v: object) -> object:
        return v  # an unknown one is refused, not ignored

    @field_validator("level_offer", mode="wrap")
    @classmethod
    def _readable(cls, v: object, read: ValidatorFunctionWrapHandler) -> object:
        return read(v)


class Automatic(BaseModel):
    """What each preference left on automatic (`None`) means for a learner
    now: the default from their level (and their native language, and how
    they like to learn), resolved exactly as the tutor's prompt resolves it
    (`Learner.automatic_preferences`). The app's settings show it beside
    "Automatisch"."""

    speaking_pace: Pace
    # An ISO code: their native language, else English (never German).
    explanations_in: str
    explanation_amount: ExplanationAmount
    corrections: Corrections
    address: Address


class Learner(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str | None = None
    native_language: str | None = None
    other_languages: list[str] = []
    timezone: str | None = None
    level: CefrLevel = CefrLevel.A1
    level_source: LevelSource = LevelSource.DEFAULT
    target_level: CefrLevel | None = None
    target_date: date | None = None
    goals: list[Goal] = []
    exam: Exam | None = None
    goal_note: str | None = None
    topics: list[str] = []
    daily_goal_minutes: int | None = None
    preferences: Preferences = Preferences()
    onboarded_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # When each field (and `preferences.<key>`) was last edited, so the latest
    # edit wins (LearnerPatch.apply). The server's bookkeeping: never sent.
    edited_at: dict[str, datetime] = Field(default_factory=dict, exclude=True)

    @computed_field
    @property
    def onboarded(self) -> bool:
        return self.onboarded_at is not None

    # The settings the tutor actually uses: their choice, else a level default.

    @property
    def pace(self) -> Pace:
        if p := self.preferences.speaking_pace:
            return p
        if self.level in (CefrLevel.A0, CefrLevel.A1):
            return Pace.SLOW
        if self.level in (CefrLevel.A2, CefrLevel.B1):
            return Pace.NORMAL
        return Pace.NATURAL

    @property
    def explanation_amount(self) -> ExplanationAmount:
        if a := self.preferences.explanation_amount:
            return a
        if self.level in (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2):
            return ExplanationAmount.OFTEN
        if self.level in (CefrLevel.B1, CefrLevel.B2):
            return ExplanationAmount.WHEN_STUCK
        return ExplanationAmount.GERMAN_ONLY

    @property
    def explanation_language(self) -> str:
        """ISO code of the language for explanations and translations."""
        lang = self.preferences.explanations_in or self.native_language or "en"
        # Explaining German in German isn't a translation; use English.
        return "en" if lang == "de" else lang

    @property
    def corrections(self) -> Corrections:
        if c := self.preferences.corrections:
            return c
        # Beginners need to get talking; the advanced want the fine points,
        # unless they asked to speak freely or to be corrected gently.
        if self.level in (CefrLevel.A0, CefrLevel.A1):
            return Corrections.LIGHT
        if self.level in (CefrLevel.A2, CefrLevel.B1):
            return Corrections.NORMAL
        easy = {LearningStyle.FREE_SPEAKING, LearningStyle.GENTLE_CORRECTIONS}
        if easy.intersection(self.learning_styles):
            return Corrections.NORMAL
        return Corrections.THOROUGH

    @property
    def address(self) -> Address:
        return self.preferences.address or Address.DU

    @property
    def learning_styles(self) -> list[LearningStyle]:
        return self.preferences.learning_styles or []

    @property
    def tutor(self) -> Tutor:
        """Who teaches them: their choice, else Nico."""
        return tutor_named(self.preferences.tutor) or NICO

    @property
    def automatic_preferences(self) -> Automatic:
        """What each of the preferences above would be on automatic: their
        own choices set aside, everything else (level, native language, how
        they like to learn) as it is."""
        bare = self.model_copy(
            update={
                "preferences": Preferences(
                    learning_styles=self.preferences.learning_styles,
                ),
            },
        )
        return Automatic(
            speaking_pace=bare.pace,
            explanations_in=bare.explanation_language,
            explanation_amount=bare.explanation_amount,
            corrections=bare.corrections,
            address=bare.address,
        )

    def noes(self, kind: LevelStep) -> list[datetime]:
        """When they said no to a level suggested that way, since they have had theirs."""
        said, since = self.preferences.level_offer, self.edited_at.get("level")
        return [no.at for no in (said.noes if said else ())
                if no.up == (kind is LevelStep.UP) and (since is None or no.at >= since)]

    def offered(self, kind: LevelStep, to: CefrLevel) -> LevelOffer:
        """That suggestion, as it would be made to them now."""
        since = self.edited_at.get("level")
        return LevelOffer(kind=kind, level=self.level, to=to,
                          since=int(since.timestamp()) if since else 0,
                          noes=len(self.noes(kind)))

    def answered(self, answer: LevelAnswerPatch, at: datetime) -> LevelAnswer | None:
        """Their answer as it is kept; None if what it answers is gone: they have
        another level by now, or have said it already (twice, or on another phone)."""
        offer = LevelOffer.named(answer.offer)
        if offer != self.offered(offer.kind, offer.to):
            return None
        up, before = offer.kind is LevelStep.UP, self.preferences.level_offer
        if answer.taken:
            return LevelAnswer(offer=offer.name, taken=True, at=at,
                               came_from=self.level if up else None)
        noes = [LevelNo(up=kind is LevelStep.UP, at=no)
                for kind in (LevelStep.UP, LevelStep.DOWN) for no in self.noes(kind)]
        return LevelAnswer(offer=offer.name, taken=False, at=at,
                           noes=[*noes, LevelNo(up=up, at=at)],
                           came_from=before.came_from if before else None)


# Fields that are NOT NULL in the table, so a patch can't send `null` for them.
_NOT_NULL = {"level", "other_languages", "goals", "topics", "preferences", "onboarded"}
# What the answer to a suggested level says (as in `edited_at`).
_ANSWERED = ("level", "preferences.level_offer")


class LearnerPatch(BaseModel):
    """`PATCH /v1/me`: only the fields sent change. Onboarding sends its
    answers here, then `onboarded: true`."""

    model_config = ConfigDict(extra="forbid")

    display_name: Name | None = None
    native_language: LanguageCode | None = None
    other_languages: Annotated[list[LanguageCode], Field(max_length=10)] | None = None
    timezone: str | None = None
    level: CefrLevel | None = None
    # With `level` only: the level comes from the course's level check ("course"), or
    # they took the one suggested to them ("tutor", with the answer that says so in
    # `preferences.level_offer`). Without it, a level sent is the learner's own word.
    level_source: Literal[LevelSource.COURSE, LevelSource.TUTOR] | None = None
    target_level: CefrLevel | None = None
    target_date: date | None = None
    goals: Annotated[list[Goal], Field(max_length=len(Goal))] | None = None
    exam: Exam | None = None
    goal_note: Note | None = None
    topics: Annotated[list[Topic], Field(max_length=15)] | None = None
    daily_goal_minutes: Annotated[int, Field(ge=1, le=240)] | None = None
    preferences: PreferencesPatch | None = None
    onboarded: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, v: str | None) -> str | None:
        if v is not None and v not in _timezones():
            raise ValueError("unknown IANA timezone")
        return v

    @field_validator("other_languages", "goals", "topics")
    @classmethod
    def _dedupe(cls, v: list | None) -> list | None:
        return list(dict.fromkeys(v)) if v is not None else None

    @model_validator(mode="after")
    def _no_nulls_for_required(self) -> Self:
        for name in self.model_fields_set & _NOT_NULL:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        if self.level_source is not None and self.level is None:
            raise ValueError("level_source says where `level` comes from: send both")
        answer = self.preferences.level_offer if self.preferences else None
        taken = LevelOffer.named(answer.offer).to if answer and answer.taken else None
        if taken != (self.level if self.level_source == LevelSource.TUTOR else None):
            raise ValueError("a suggested level goes with the answer that takes it")
        return self

    def apply(self, learner: Learner, now: datetime,
              edited_at: datetime | None = None) -> Learner:
        """The learner with this patch applied (nothing is saved here).

        `edited_at` is when the learner made the change (the app's `Edited-At`,
        never later than `now`; absent: now). A field, or a preference, edited
        later than that keeps its value: the latest edit wins, whatever order
        edits from two devices (or from one that was offline) arrive in."""
        at = min(edited_at or now, now)
        times = dict(learner.edited_at)
        answer = self.preferences.level_offer if self.preferences else None
        if answer and learner.answered(answer, at):
            # They were asked after all of this, whatever their phone's clock says.
            at = max([at, *(times[name] for name in _ANSWERED if name in times)])
        patch = self._that_counts(learner, at)
        changes = patch.model_dump(exclude_unset=True,
                                   exclude={"preferences", "onboarded", "level_source"})
        if "level" in changes:
            # Their own word, unless the patch names who it came from.
            changes["level_source"] = patch.level_source or LevelSource.SELF_REPORTED
        if patch.preferences is not None:
            merged = learner.preferences.model_dump(exclude_none=True) | (
                patch.preferences.model_dump(exclude_unset=True)
            )
            for name in ("placement", "voice_consent", "writing_consent"):
                if merged.get(name) and name in patch.preferences.model_fields_set:
                    # When it was taken, or said, is the server's to say.
                    merged[name] = merged[name] | {"at": now}
            if answer := patch.preferences.level_offer:
                merged["level_offer"] = learner.answered(answer, at)
            changes["preferences"] = Preferences.model_validate(merged)
        if patch.onboarded is True and learner.onboarded_at is None:
            changes["onboarded_at"] = now
        elif patch.onboarded is False:
            changes["onboarded_at"] = None
        for name in patch.model_fields_set - {"preferences", "level_source"}:
            times[name] = at
        if patch.preferences is not None:
            for name in patch.preferences.model_fields_set:
                times[f"preferences.{name}"] = at
        changes["edited_at"] = times
        # Re-validate so the result is exactly what a fresh read would give.
        return Learner.model_validate(learner.model_dump() | changes)

    def _that_counts(self, learner: Learner, at: datetime) -> "LearnerPatch":
        """This patch without what was edited after `at`, and without the answer to a
        suggested level that is gone."""
        answer = self.preferences.level_offer if self.preferences else None
        gone = _ANSWERED if answer and learner.answered(answer, at) is None else ()

        def later(name: str) -> bool:
            edited = learner.edited_at.get(name)
            return name in gone or (edited is not None and edited > at)

        # `level_source` goes where `level` goes.
        fields = {name: getattr(self, name) for name in self.model_fields_set
                  if name != "preferences"
                  and not later("level" if name == "level_source" else name)}
        dropped = len(fields) < len(self.model_fields_set - {"preferences"})
        if self.preferences is not None:
            sent = self.preferences.model_fields_set
            keep = {name: getattr(self.preferences, name) for name in sent
                    if not later(f"preferences.{name}")}
            dropped = dropped or len(keep) < len(sent)
            if keep:
                fields["preferences"] = PreferencesPatch.model_construct(
                    _fields_set=set(keep), **keep)
        if not dropped:
            return self
        return LearnerPatch.model_construct(_fields_set=set(fields), **fields)


# A conversation this long before the agreed time is the agreed call.
CALL_EARLY = timedelta(minutes=30)


# How the review's notes for next time end (app/brain/review.py): how they really spoke,
# beside the level they gave themselves.
SPOKE_AT = "They spoke at about {level} today."
_SPOKE_AT = re.compile(re.escape(SPOKE_AT).replace(r"\{level\}", "([ABC][0-2])"))
LEVEL_ALONE = f"({_SPOKE_AT.pattern})"  # as Postgres' `substring` reads it: all of it


def level_alone(notes: str | None) -> str:
    """Of his notes only how well they spoke: nothing of what they told."""
    found = _SPOKE_AT.search(notes or "")
    return found[0] if found else ""


def level_heard(notes: str | None) -> CefrLevel | None:
    """The level his notes say they spoke at; None: they don't say."""
    found = _SPOKE_AT.search(notes or "")
    return CefrLevel(found[1]) if found and found[1] in list(CefrLevel) else None


# When they last deleted something the tutor knew of their life (app/facts/forget.py): it
# stands beside their other edits, in `learners.edited_at`.
DELETED = "facts"


def deleted_since(edited_at: Mapping[str, Any], since: datetime | None) -> bool:
    """Whether that was after `since`: then a conversation that began there may be about
    the thing, and he notes nothing of it. `edited_at`: also as the database has it."""
    at = edited_at.get(DELETED)
    if at is None or since is None:
        return False
    return (at if isinstance(at, datetime) else datetime.fromisoformat(at)) >= since


@dataclass(frozen=True)
class History:
    """What the tutor needs to know about earlier sessions."""

    sessions: int = 0
    last_started_at: datetime | None = None
    last_notes: str | None = None
    # False: the history couldn't be read, so nothing may be claimed about it
    # (least of all that this is a first conversation).
    loaded: bool = True
    # Whose the last conversation was; None: unknown, taken as this tutor's.
    last_tutor: TutorId | None = None
    # Who wrote `last_notes`; None: unknown, taken as this tutor's.
    notes_tutor: TutorId | None = None
    # How many of `sessions` each tutor had; None: unknown.
    by_tutor: dict[TutorId, int] | None = None
    # The call agreed last (app/brain/next_call.py) that hasn't happened yet:
    # its time, and what the tutor wanted to ask. None: none.
    call_at: datetime | None = None
    call_question: str | None = None
    # Whether he may offer another one by himself: not after two in a row that
    # nobody took (app/learners/missed_calls.py).
    offer_call: bool = True

    @property
    def spoke_at(self) -> CefrLevel | None:
        """The level they spoke at last time; None: the notes don't say."""
        return level_heard(self.last_notes)

    @property
    def says_more(self) -> bool:
        """Whether his notes say more than that level."""
        return bool(_SPOKE_AT.sub("", self.last_notes or "").strip())

    def with_tutor(self, tutor: Tutor) -> int:
        """How many conversations they have had with this tutor."""
        if self.by_tutor is None:
            return self.sessions
        return self.by_tutor.get(tutor.id, 0)


@cache
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


def first_name(full_name: str | None) -> str | None:
    """What to call someone by default: the first word of their name."""
    if not full_name or not full_name.split():
        return None
    return full_name.split()[0][:60]
