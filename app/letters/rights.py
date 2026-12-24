"""How many letters a learner may have marked. A stand-in: everyone has LETTERS_FREE, and
nothing can be bought. Once the shop knows what a learner has (`rights_of(...).letters`),
this is the one place that asks it.

A letter counts once its result is there, never one that couldn't be marked."""

from app.core.config import Settings
from app.learners.schemas import Learner


async def letters_of(settings: Settings, learner: Learner) -> int:
    return settings.letters_free
