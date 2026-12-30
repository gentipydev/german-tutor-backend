"""What stays of a rehearsal once it is over. The appointment itself goes two
weeks after its date, or when the learner deletes it, but a conversation's
prompt, its result and what its review writes may stay until the account is
deleted. So none of them says what the appointment is about: it may be an
illness, the residence, money. The app promises it: "Gespeichert wird der Text
nur auf diesem Handy."

- **The prompt** (`tutor_sessions.instructions`) is stored without the tutor's
  script (`Play.private`): their three sentences are in it.
- **The result** (`tutor_sessions.mission_result`) has the numbers of the
  sentences they used, 0 to 2, also in their own words (app/appointments/said.py).
  The phone has the words.
- **The review's** summary, notes, recap and title are ours, the same for every
  rehearsal, whatever the model wrote.

What the two said, the corrections and the words stay in the learner's notebook, as after
every conversation: they are what the learner practises with, and the page says so. The
tutor himself is never quoted from them later (`totals_statement` in
app/brain/repository.py)."""

from typing import TYPE_CHECKING, Literal, TypeVar
from uuid import UUID

from sqlalchemy import func

from app.appointments.said import says
from app.appointments.situations import Situation
from app.learners.schemas import Address, Learner
from app.live.mission import result_of
from app.sessions.models import TutorSessionRow
from app.topics.schemas import Mission

if TYPE_CHECKING:
    from app.brain.review import SessionReview

    Review = TypeVar("Review", bound=SessionReview)

# What says that a stored result is a rehearsal's: the appointment's id.
_WHOSE = "appointment"
# And that it was the call about a letter.
_LETTER = "letter"

Rehearsed = Literal["appointment", "call"]


def result_kept(appointment_id: UUID, situation: Situation, mission: Mission,
                learner_turns: list[str], seconds: float) -> dict:
    result = result_of(mission, learner_turns, seconds)
    used = [n for n, p in enumerate(mission.phrases)
            if p.de in result["used"] or says(p.de, learner_turns)]
    kept = result | {"used": used, _WHOSE: str(appointment_id)}
    return kept | {_LETTER: True} if situation.letter else kept


def rehearsed(result: dict | None) -> Rehearsed | None:
    """What a stored result is the rehearsal of; None: of nothing."""
    if not result or _WHOSE not in result:
        return None
    return "call" if result.get(_LETTER) else "appointment"


def is_rehearsal():
    """The same as a condition on `tutor_sessions`."""
    return func.coalesce(TutorSessionRow.mission_result.has_key(_WHOSE), False)


def review_kept(review: "Review", learner: Learner, what: Rehearsed = "appointment") -> "Review":
    """The review of a rehearsal, without what it was about."""
    sie = learner.address == Address.SIE
    if what == "call":
        return review.model_copy(update={
            "summary": "They rehearsed a phone call to an office.",
            "notes_for_next_time": "Last time they rehearsed a phone call to an office.",
            "recap_de": ("Sie haben einen Anruf geübt. Ihre drei Sätze stehen bei Ihrem Brief."
                         if sie else
                         "Du hast einen Anruf geübt. Deine drei Sätze stehen bei deinem Brief."),
            "recap_en": ("You practised a phone call. Your three sentences are with your "
                         "letter."),
            "title_de": "Ihr Anruf" if sie else "Dein Anruf",
            "title_en": "Your phone call",
        })
    return review.model_copy(update={
        "summary": "They rehearsed an appointment of their own.",
        "notes_for_next_time": "Last time they rehearsed an appointment of their own.",
        "recap_de": ("Sie haben für Ihren Termin geübt. Ihre drei Sätze stehen bei "
                     "Ihrem Termin." if sie else
                     "Du hast für deinen Termin geübt. Deine drei Sätze stehen bei "
                     "deinem Termin."),
        "recap_en": ("You practised for your appointment. Your three sentences are with "
                     "your appointment."),
        "title_de": "Ihr Termin" if sie else "Dein Termin",
        "title_en": "Your appointment",
    })
