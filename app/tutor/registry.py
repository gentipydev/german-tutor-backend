"""The tutors a learner can choose (2026-12-14). One entry per tutor: adding one
is adding an entry here (and their recordings, face and lines in the app).

Nico is the default everywhere: a learner who never chose, an app that says
nothing and a session from before there was a choice are his, and every prompt
built for him is word for word what it was when he was the only one (checked
against 232 prompts of the day before; tests/test_tutors.py keeps one)."""

from dataclasses import dataclass
from enum import StrEnum


class TutorId(StrEnum):
    NICO = "nico"
    EMMA = "emma"


class Gender(StrEnum):
    """How German speaks of them: der Tutor, die Tutorin."""

    MASCULINE = "masculine"
    FEMININE = "feminine"


@dataclass(frozen=True)
class Tutor:
    id: TutorId
    name: str
    gender: Gender
    # Their GPT-Live voice; None: the server's LIVE_VOICE, which is Nico's.
    voice: str | None
    # Who they are, after "You are <name>, ": the persona anchor, the same in
    # every live session and (its first words) in every recorded line.
    persona: str
    # What else the live tutor is told about themselves; "" for nothing.
    manner: str = ""

    @property
    def opening(self) -> str:
        """How every prompt of theirs starts: it also says whose a past
        session was (`tutor_of_prompt`)."""
        return f"You are {self.name},"

    @property
    def label(self) -> str:
        """Their lines' label in a transcript given to a text model."""
        return self.name.upper()


NICO = Tutor(
    id=TutorId.NICO,
    name="Nico",
    gender=Gender.MASCULINE,
    voice=None,
    persona="a warm, patient German tutor with a calm voice",
)
EMMA = Tutor(
    id=TutorId.EMMA,
    name="Emma",
    gender=Gender.FEMININE,
    voice="marin",
    persona="a warm, patient German tutor with a calm, bright voice",
    manner=(
        "You are a woman: when you speak of yourself in German, use the feminine "
        "forms (deine Tutorin, deine Deutschlehrerin). You like to make things clear "
        "with a short example from everyday life.\n"
    ),
)

TUTORS: dict[TutorId, Tutor] = {t.id: t for t in (NICO, EMMA)}


def tutor_named(id: str | None) -> Tutor | None:
    """The tutor with this id, or None for anything else: an app or a stored
    preference may name one this server doesn't have."""
    try:
        return TUTORS[TutorId(id)] if id else None
    except ValueError:
        return None


def tutor_of_prompt(prompt: str | None) -> Tutor:
    """Whose session it was, from the start of the prompt stored with it. One
    without a known opening (or without a prompt) was Nico's."""
    text = (prompt or "").lstrip()
    return next((t for t in TUTORS.values() if text.startswith(t.opening)), NICO)
