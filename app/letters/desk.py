"""A letter on its way from the phone to its result. It is marked by work of its own
(`Jobs`), not by the request: that takes about half a minute, and a phone may be gone by
then. What a stopped server left behind is found again (`mark_left_behind_forever`)."""

import asyncio
import logging
from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from app.brain.llm import TextModel
from app.brain.mastery import rule_for
from app.brain.review import Jobs
from app.core.config import Settings
from app.core.course import BEGINNERS, levels_of
from app.grammar.cards import GrammarCache, GrammarRepository
from app.learners.schemas import Learner
from app.letters.marking import mark
from app.letters.models import Letter
from app.letters.repository import LetterRepository, utc_now
from app.exam.sheet import points_of
from app.letters.tasks import task_of
from app.numbers.events import note

log = logging.getLogger(__name__)

FIRST_AFTER, EVERY = 20.0, 300.0


@dataclass
class Desk:
    settings: Settings
    letters: LetterRepository
    model: TextModel
    jobs: Jobs
    grammar: GrammarRepository
    cards: GrammarCache

    def begin(self, letter_id: UUID, learner: Learner) -> None:
        self.jobs.spawn(self.mark(letter_id, learner), f"letter {letter_id}")

    async def _cards(self, learner: Learner) -> Collection[str]:
        """The rules with a page in this learner's grammar; none if they can't be read."""
        theirs = frozenset(levels_of(self.settings, learner.id)) - frozenset(BEGINNERS)
        try:
            return (await self.cards.cards(self.grammar.cards)).keys(theirs)
        except Exception:
            log.warning("a letter is marked without the grammar's pages", exc_info=True)
            return ()

    async def mark(self, letter_id: UUID, learner: Learner) -> None:
        letter = await self.letters.claim(letter_id, utc_now())
        if letter is None:
            return  # another try has it
        try:
            task = task_of(letter.task)
            if task is None:
                raise LookupError(letter.task)
            marked = await mark(self.model, self.settings, learner, task, letter.body,
                                await self._cards(learner))
            kept = await self.letters.keep(letter, rule_for(self.settings, learner), marked,
                                           utc_now())
        except asyncio.CancelledError:
            # Shutting down: the next server finds it.
            await asyncio.shield(self._give_back(letter, "waiting"))
            raise
        except Exception as e:
            log.warning("letter %s wasn't marked: %s", letter_id, type(e).__name__)
            await self._give_back(letter, "failed")
            return
        if not kept:
            return
        points = points_of(marked.sheet)
        log.info("letter %s marked: %d points, %d mistakes, $%.4f", letter_id, points,
                 len(marked.marks), marked.cost_usd)
        note(learner.id, "letter.marked", points=points, seconds=letter.seconds)

    async def _give_back(self, letter: Letter, status: str) -> None:
        try:
            await self.letters.give_back(letter, status, utc_now())
        except Exception:  # (then it is found as one left behind)
            log.warning("letter %s couldn't be given back", letter.id, exc_info=True)

    async def left_behind(self) -> int:
        found = await self.letters.left_behind(utc_now())
        for letter_id, learner in found:
            self.begin(letter_id, learner)
        return len(found)


async def mark_left_behind_forever(desk: Desk, *, first: float = FIRST_AFTER,
                                   every: float = EVERY) -> None:
    await asyncio.sleep(first)
    while True:
        try:
            if n := await desk.left_behind():
                log.info("%d letters were left behind and are marked now", n)
        except Exception:
            log.warning("looking for letters left behind failed", exc_info=True)
        await asyncio.sleep(every)
