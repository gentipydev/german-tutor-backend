"""What stays of a rehearsal once it is over. The appointment itself goes two
weeks after its date, or when the learner deletes it, but a conversation's
prompt, its result and what its review writes may stay until the account is
deleted. So none of them says what the appointment is about: it may be an
illness, the residence, money. The app promises it: "Gespeichert wird der Text
nur auf diesem Handy."

- **The prompt** (`tutor_sessions.instructions`) is stored without the tutor's
  script (`Play.private`): their three sentences are in it.
- **The result** (`tutor_sessions.mission_result`) has the numbers of the
  sentences they used, 0 to 2. The phone has the words.
- **The review's** summary, notes, recap and title are ours, the same for every
  rehearsal, whatever the model wrote. Its corrections and words stay, as after
  every conversation: they are what the learner practises with."""

from typing import TYPE_CHECKING, TypeVar
from uuid import UUID

from app.learners.schemas import Address, Learner
from app.live.mission import result_of
from app.topics.schemas import Mission

if TYPE_CHECKING:
    from app.brain.review import SessionReview

    Review = TypeVar("Review", bound=SessionReview)

# What says that a stored result is a rehearsal's: the appointment's id.
_WHOSE = "appointment"


def result_kept(appointment_id: UUID, mission: Mission, learner_turns: list[str],
                seconds: float) -> dict:
    result = result_of(mission, learner_turns, seconds)
    sentences = [p.de for p in mission.phrases]
    return result | {"used": [sentences.index(p) for p in result["used"]],
                     _WHOSE: str(appointment_id)}


def is_rehearsal(result: dict | None) -> bool:
    return bool(result) and _WHOSE in result


def review_kept(review: "Review", learner: Learner) -> "Review":
    """The review of a rehearsal, without what it was about."""
    sie = learner.address == Address.SIE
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
