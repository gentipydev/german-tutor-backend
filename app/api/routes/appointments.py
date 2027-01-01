"""The learner's own appointments: what there is to choose from, and theirs. The
letters they phone an office about are made, read and rehearsed the same way, but
listed apart (`letters`): an app that doesn't know them sees none.

The app chooses an appointment's id. `PUT /v1/appointments/{id}` makes it, moves
it to another date and writes its rehearsal anew, so a request sent twice never
makes two. An offered reason that comes back as `matter` gets its ready rehearsal
at once. What the learner wrote themself goes to the model that words the rehearsal.
Neither is ever stored; a wording from a private place, or with something private in
it, isn't either (`kept` is false then): the app keeps it, and sends it back with the
matter before a rehearsal (`wording`). It passes the same check as the model's
then, so the three sentences stay the ones the learner has been saying."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from functools import cache
from typing import Annotated
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.api.deps import current_learner, only_if_on
from app.appointments.models import Appointment
from app.appointments.check import problems
from app.appointments.personal import (
    Draft,
    DraftPhrase,
    Tries,
    Wordings,
    clean,
    get_tries,
    get_wordings,
    may_be_kept,
    mission_from,
    personal,
)
from app.appointments.repository import AppointmentRepository, get_appointments
from app.appointments.script import ROUNDS
from app.appointments.situations import (
    ASK_FIRST,
    BY_ID,
    GENERAL,
    LETTERS,
    NOT_UNDERSTOOD,
    NOT_UNDERSTOOD_PHONE,
    PHONE_HELLO,
    REASONS,
    SHOW,
    SITUATIONS,
    Checked,
    Question,
    Situation,
    every,
    named,
    offered,
    played,
)
from app.appointments.sound import clip_name
from app.brain.llm import TextModel, text_model_for
from app.core.config import Settings, get_settings
from app.facts.models import Fact, new_fact
from app.learners.schemas import Learner
from app.topics.schemas import Mission

router = APIRouter(tags=["appointments"], dependencies=[Depends(only_if_on("appointments"))])

Me = Annotated[Learner, Depends(current_learner)]
Appointments = Annotated[AppointmentRepository, Depends(get_appointments)]
Held = Annotated[Wordings, Depends(get_wordings)]


def get_appointments_model(
    settings: Annotated[Settings, Depends(get_settings)],
) -> TextModel | None:
    """Who words the rehearsals; None with the brain off: the situations count."""
    return text_model_for(settings) if settings.brain_enabled else None


class Both(BaseModel):
    de: str
    en: str


class CheckedOut(Both):
    source: str
    url: str
    read: date


class SaidOut(Both):
    # The recording that says it, if the app has it (app/appointments/sound.py).
    sound: str | None


class PhraseOut(SaidOut):
    # Other ways to say it.
    other: list[str]


class NumberOut(CheckedOut):
    number: str  # as it is written
    dial: str


class QuestionOut(SaidOut):
    # Two good answers, where there are some of ours.
    short: Both | None
    full: Both | None


class ReasonOut(BaseModel):
    """What people go there for: a rehearsal of its own, ready as it is."""

    id: str
    matter: Both | None  # null: the general version, for words of their own
    role: Both
    scene: Both
    first_words: QuestionOut
    phrases: list[PhraseOut]
    questions: list[QuestionOut]
    papers: list[CheckedOut]
    # Under them, where what to bring isn't the same everywhere.
    ask_first: CheckedOut | None
    facts: list[CheckedOut]
    numbers: list[NumberOut]


class SituationOut(BaseModel):
    """`matters`, `facts`, `situation` and `phrases` are what an app from before
    the reasons reads (30 December 2026): of the general version, so that they fit
    whatever was chosen."""

    id: str
    letter: bool  # they phone the office about it; the day is that of the call
    # The reason can be private: the tutor is told nothing of it, nor is it kept.
    private: bool
    name: Both
    other_names: list[str]
    role: Both  # in the masculine form: the app shows it in a list
    matters: list[Both]
    facts: list[CheckedOut]
    # Ready to rehearse as it is, also without a connection to the model.
    situation: Both
    phrases: list[Both]
    reasons: list[ReasonOut]
    general: ReasonOut


class DayOut(BaseModel):
    """For the day itself, wherever it is."""

    show: SaidOut  # the line to show at a counter, or to say on the phone
    not_understood: list[SaidOut]
    not_understood_phone: list[SaidOut]
    phone_hello: SaidOut


class SituationsOut(BaseModel):
    situations: list[SituationOut]
    letters: list[SituationOut]
    day: DayOut
    # How many rounds a rehearsal can have: `?round=` of a call.
    rounds: int = len(ROUNDS)


class AppointmentOut(BaseModel):
    id: UUID
    situation: str
    letter: bool
    at: datetime
    day_only: bool
    # When the tutor (and the phone) may ask how it was.
    over_at: datetime
    asked: bool
    # Which of the place's reasons it is, or "general".
    reason: str
    # Whether it has a wording of its own (an offered reason's, too), and whether
    # that is kept with it.
    personal: bool
    kept: bool
    scene: Both
    phrases: list[SaidOut]


class AppointmentsOut(BaseModel):
    appointments: list[AppointmentOut]
    letters: list[AppointmentOut]


class WordingIn(BaseModel):
    """The scene and the three sentences, as an earlier answer had them, and which
    reason they were made from (null: from an app that didn't know it)."""

    scene: Both
    phrases: list[Both] = Field(min_length=3, max_length=3)
    reason: str | None = None


class AppointmentIn(BaseModel):
    situation: str
    # With `day_only`: noon of that day, on the learner's clock.
    at: AwareDatetime
    day_only: bool = False
    # In their own words, in any language. Null: the wording stays as it is.
    matter: str | None = Field(None, max_length=1000)
    # With `matter`: the wording it had. Unusable: a new one is written.
    wording: WordingIn | None = None

    @field_validator("situation")
    @classmethod
    def _one_we_have(cls, v: str) -> str:
        if v not in BY_ID:
            raise ValueError("no such place")
        return v


def _both(of) -> Both:
    return Both(de=of.de, en=of.en)


def _said(of) -> SaidOut:
    return SaidOut(de=of.de, en=of.en, sound=clip_name(of.de))


def _checked(them: Sequence[Checked]) -> list[CheckedOut]:
    return [CheckedOut(**_facts_of(c)) for c in them]


def _facts_of(c: Checked) -> dict:
    return {"de": c.de, "en": c.en, "source": c.source, "url": c.url, "read": c.read}


def _question(q: Question) -> QuestionOut:
    return QuestionOut(**_said(q).model_dump(), short=_both(q.short) if q.short else None,
                       full=_both(q.full) if q.full else None)


def _reason_out(s: Situation) -> ReasonOut:
    m = s.mission
    return ReasonOut(
        id=s.reason,
        matter=None if s.reason == GENERAL else Both(de=s.matters[0][0], en=s.matters[0][1]),
        role=Both(de=m.role.m, en=m.role.en), scene=_both(m.situation),
        first_words=_question(s.first_words),
        phrases=[PhraseOut(**_said(p).model_dump(), other=list(ways))
                 for p, ways in zip(m.phrases, s.ways, strict=True)],
        questions=[_question(q) for q in s.questions],
        papers=_checked(s.papers), facts=_checked(s.facts),
        ask_first=CheckedOut(**_facts_of(ASK_FIRST)) if s.ask_first else None,
        numbers=[NumberOut(number=n.number, dial=n.dial, **_facts_of(n.what))
                 for n in s.numbers])


def _situation_out(s: Situation) -> SituationOut:
    m = s.mission
    return SituationOut(
        id=s.id, letter=s.letter, private=s.sensitive, name=Both(de=s.name_de, en=s.name_en),
        other_names=list(s.other_names),
        role=Both(de=m.role.m, en=m.role.en),
        matters=[Both(de=de, en=en) for de, en in s.matters], facts=_checked(s.facts),
        situation=_both(m.situation), phrases=[_both(p) for p in m.phrases],
        reasons=[_reason_out(r) for r in REASONS[s.id]], general=_reason_out(s))


@cache
def _all_of_them() -> SituationsOut:
    return SituationsOut(
        situations=[_situation_out(s) for s in SITUATIONS],
        letters=[_situation_out(s) for s in LETTERS],
        day=DayOut(show=_said(SHOW), not_understood=[_said(x) for x in NOT_UNDERSTOOD],
                   not_understood_phone=[_said(x) for x in NOT_UNDERSTOOD_PHONE],
                   phone_hello=_said(PHONE_HELLO)))


def _out(a: Appointment, held: Wordings) -> AppointmentOut:
    own = a.mission or held.get(a.id)
    m = own or a.situation.mission
    return AppointmentOut(
        id=a.id, situation=a.situation_id, letter=a.situation.letter, at=a.at,
        day_only=a.fact.day_only, over_at=a.over_at, asked=a.fact.asked_at is not None,
        reason=played(a.situation_id, own).reason, personal=own is not None,
        kept=a.mission is not None, scene=_both(m.situation),
        phrases=[_said(p) for p in m.phrases])


@router.get("/appointments/situations")
async def situations(_: Me) -> SituationsOut:
    """The places and the letters, each with its reasons, its checked facts and where
    they are from."""
    return _all_of_them()


@router.get("/appointments")
async def my_appointments(learner: Me, repo: Appointments, held: Held) -> AppointmentsOut:
    theirs = await repo.of(learner.id, datetime.now(UTC))
    return AppointmentsOut(
        appointments=[_out(a, held) for a in theirs if not a.situation.letter],
        letters=[_out(a, held) for a in theirs if a.situation.letter])


@router.put("/appointments/{appointment_id}")
async def put_appointment(
    appointment_id: UUID, body: AppointmentIn, learner: Me, repo: Appointments, held: Held,
    model: Annotated[TextModel | None, Depends(get_appointments_model)],
    settings: Annotated[Settings, Depends(get_settings)],
    tries: Annotated[Tries, Depends(get_tries)],
) -> AppointmentOut:
    """Makes the appointment, or changes it. Only for words of their own it waits for the
    model, at most some seconds; without it the place's general version is there."""
    now = datetime.now(UTC)
    situation = BY_ID[body.situation]
    before = await repo.get(learner.id, appointment_id, now)
    fact = _fact(appointment_id, situation, body, before, now)
    if fact is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a date we can use")
    mission: Mission | None = None
    ready = offered(situation.id, body.matter or "")
    if ready is not None:
        mission = ready.mission
    elif matter := clean(body.matter):
        mission = _as_it_was(body.wording, situation, held.get(appointment_id), matter, learner)
        if mission is None and model is not None and tries.take(learner.id):
            mission = await personal(model, settings, situation, matter, learner.level)
    elif before is not None and before.situation_id == situation.id:
        mission = before.mission or held.get(appointment_id)
    kept = mission if mission is not None and may_be_kept(mission, situation) else None
    a = Appointment(appointment_id, situation.id, fact, kept)
    if not await repo.put(learner.id, a, now):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such appointment")
    held.put(appointment_id, mission if kept is None else None)
    return _out(a, held)


def _as_it_was(wording: WordingIn | None, situation: Situation, held: Mission | None,
               matter: str, learner: Learner) -> Mission | None:
    """The wording the app kept, if it passes the check now, too."""
    if wording is None:
        return None
    draft = Draft(situation_de=wording.scene.de, situation_en=wording.scene.en,
                  phrases=[DraftPhrase(de=p.de, en=p.en) for p in wording.phrases])
    nearest = named(situation.id, wording.reason) or _by_its_words(draft, situation, held)
    made = mission_from(draft, nearest)
    if not isinstance(made, Mission) or problems(made, nearest, matter, learner.level):
        return None
    return made


def _by_its_words(draft: Draft, situation: Situation, held: Mission | None) -> Situation:
    """The reason a wording was made from, for an app that doesn't say it: the one we
    still hold it with, or the one that has most of its sentences."""
    said = {p.de for p in draft.phrases}
    if held is not None and {p.de for p in held.phrases} == said:
        return played(situation.id, held)
    shared = [(sum(p.de in said for p in s.mission.phrases), s) for s in every(situation.id)]
    most = max(n for n, _ in shared)
    nearest = [s for n, s in shared if n == most]
    return nearest[0] if len(nearest) == 1 else situation


def _fact(appointment_id: UUID, situation: Situation, body: AppointmentIn,
          before: Appointment | None, now: datetime) -> Fact | None:
    """What the tutor will know of it: the date and the kind of place. It keeps
    its id while the appointment lives; moved to another date, it is asked about
    again."""
    fact = new_fact("appointment", situation.fact_de, now, happens_at=body.at.astimezone(UTC),
                    day_only=body.day_only, ours=True)
    if fact is None:
        return None
    same_day = before is not None and before.at == fact.happens_at
    return Fact(uuid5(appointment_id, "fact"), fact.kind, fact.text_de, fact.expires_at,
                fact.happens_at, fact.day_only,
                before.fact.asked_at if same_day else None, fact.created_at)


@router.delete("/appointments/{appointment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_appointment(appointment_id: UUID, learner: Me, repo: Appointments,
                             held: Held) -> None:
    """It goes, and what the tutor knows of it."""
    if not await repo.delete(learner.id, appointment_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such appointment")
    held.put(appointment_id, None)
