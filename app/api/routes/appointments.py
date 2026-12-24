"""The learner's own appointments: what there is to choose from, and theirs. The
letters they phone an office about are made, read and rehearsed the same way, but
listed apart (`letters`): an app that doesn't know them sees none.

The app chooses an appointment's id. `PUT /v1/appointments/{id}` makes it, moves
it to another date and writes its rehearsal anew, so a request sent twice never
makes two. What the learner wrote about it (`matter`) goes to the model that
words the rehearsal and is never stored; a wording with something private in it
isn't either (`kept` is false then): the app keeps it, and sends it back with the
matter before a rehearsal (`wording`). It passes the same check as the model's
then, so the three sentences stay the ones the learner has been saying."""

from datetime import UTC, date, datetime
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
from app.appointments.situations import BY_ID, LETTERS, SITUATIONS, Situation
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


class SituationOut(BaseModel):
    id: str
    letter: bool  # they phone the office about it; the day is that of the call
    name: Both
    role: Both  # in the masculine form: the app shows it in a list
    matters: list[Both]
    facts: list[CheckedOut]
    # Ready to rehearse as it is, also without a connection to the model.
    situation: Both
    phrases: list[Both]


class SituationsOut(BaseModel):
    situations: list[SituationOut]
    letters: list[SituationOut]


class AppointmentOut(BaseModel):
    id: UUID
    situation: str
    letter: bool
    at: datetime
    day_only: bool
    # When the tutor (and the phone) may ask how it was.
    over_at: datetime
    asked: bool
    # Whether this is their own wording, and whether it is kept with it.
    personal: bool
    kept: bool
    scene: Both
    phrases: list[Both]


class AppointmentsOut(BaseModel):
    appointments: list[AppointmentOut]
    letters: list[AppointmentOut]


class WordingIn(BaseModel):
    """The scene and the three sentences, as an earlier answer had them."""

    scene: Both
    phrases: list[Both] = Field(min_length=3, max_length=3)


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


def _situation_out(s: Situation) -> SituationOut:
    m = s.mission
    return SituationOut(
        id=s.id, letter=s.letter, name=Both(de=s.name_de, en=s.name_en), role=Both(de=m.role.m, en=m.role.en),
        matters=[Both(de=de, en=en) for de, en in s.matters],
        facts=[CheckedOut(de=f.de, en=f.en, source=f.source, url=f.url, read=f.read)
               for f in s.facts],
        situation=Both(de=m.situation.de, en=m.situation.en),
        phrases=[Both(de=p.de, en=p.en) for p in m.phrases])


def _out(a: Appointment, held: Wordings) -> AppointmentOut:
    own = a.mission or held.get(a.id)
    m = own or a.situation.mission
    return AppointmentOut(
        id=a.id, situation=a.situation_id, letter=a.situation.letter, at=a.at,
        day_only=a.fact.day_only, over_at=a.over_at, asked=a.fact.asked_at is not None, personal=own is not None,
        kept=a.mission is not None, scene=Both(de=m.situation.de, en=m.situation.en),
        phrases=[Both(de=p.de, en=p.en) for p in m.phrases])


@router.get("/appointments/situations")
async def situations(_: Me) -> SituationsOut:
    """The places and the letters, each with its checked facts and where they are
    from."""
    return SituationsOut(situations=[_situation_out(s) for s in SITUATIONS],
                         letters=[_situation_out(s) for s in LETTERS])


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
    """Makes the appointment, or changes it. It waits for the model at most some
    seconds; without it the situation's own wording is there."""
    now = datetime.now(UTC)
    situation = BY_ID[body.situation]
    before = await repo.get(learner.id, appointment_id, now)
    fact = _fact(appointment_id, situation, body, before, now)
    if fact is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "not a date we can use")
    mission: Mission | None = None
    if matter := clean(body.matter):
        mission = _as_it_was(body.wording, situation, matter, learner)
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


def _as_it_was(wording: WordingIn | None, situation: Situation, matter: str,
               learner: Learner) -> Mission | None:
    """The wording the app kept, if it passes the check now, too."""
    if wording is None:
        return None
    made = mission_from(
        Draft(situation_de=wording.scene.de, situation_en=wording.scene.en,
              phrases=[DraftPhrase(de=p.de, en=p.en) for p in wording.phrases]), situation)
    if not isinstance(made, Mission) or problems(made, situation, matter, learner.level):
        return None
    return made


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
