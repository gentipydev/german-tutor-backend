"""What stays of a rehearsal once it is over. The appointment itself goes two
weeks after its date, or when the learner deletes it, but a conversation's
prompt, its result and what its review writes may stay until the account is
deleted. So none of them says what the appointment is about: it may be an
illness, the residence, money. The app promises it: "Gespeichert wird der Text
nur auf diesem Handy."

- **The prompt** (`tutor_sessions.instructions`) is stored without the tutor's
  script (`Play.private`): their three sentences are in it.
- **The result** (`tutor_sessions.mission_result`) has the numbers of the
  sentences they used, 0 to 2, also in their own words (app/appointments/said.py), and
  which round it was. The phone has the words. Whose rehearsal it is stands there from the
  call's first moment (`begun`): a server that stops in the middle writes no result, and the
  review would take it for an ordinary talk.
- **The review's** summary, notes, recap and title are ours, the same for every
  rehearsal, whatever the model wrote.

What the two said, the corrections and the words stay in the learner's notebook, as after
every conversation: they are what the learner practises with, and the page says so. The
tutor himself is never quoted from them later (`totals_statement` in
app/brain/repository.py)."""

from collections.abc import Callable
from typing import TYPE_CHECKING, Literal, TypeVar
from uuid import UUID

from sqlalchemy import func

from app.appointments.said import is_said
from app.appointments.situations import Situation
from app.learners.schemas import Address, Learner
from app.live.mission import MIN_TURNS, result_of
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


def begun(appointment_id: UUID, situation: Situation, round: int) -> dict:
    """What says from its first moment on that a call is a rehearsal, and whose."""
    mark = {_WHOSE: str(appointment_id), "round": round}
    return mark | {_LETTER: True} if situation.letter else mark


def result_kept(appointment_id: UUID, situation: Situation, mission: Mission,
                learner_turns: list[str], seconds: float, *, round: int, over: bool) -> dict:
    """`over`: the scene came to its end, so it is done, however short it was."""
    result = result_of(mission, learner_turns, seconds)
    used = [n for n, p in enumerate(mission.phrases) if is_said(p.de, learner_turns)]
    played = over and (result["turns"] >= MIN_TURNS or len(used) == len(mission.phrases))
    return (result | {"used": used, "done": result["done"] or played}
            | begun(appointment_id, situation, round))


def all_said(mission: Mission) -> Callable[[list[str]], bool]:
    """Whether the learner has said all its sentences, from their turns so far. Asked again
    and again in one call: it remembers, and looks only at what has come since."""
    to_say, seen = {p.de for p in mission.phrases}, 0

    def look(turns: list[str]) -> bool:
        nonlocal seen
        # (The last turn may have grown, and one said in two pieces began before it.)
        new = turns[max(0, seen - 2):]
        seen = len(turns)
        to_say.difference_update([s for s in to_say if is_said(s, new)])
        return not to_say

    return look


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
