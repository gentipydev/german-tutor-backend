"""A tutor who remembers (app/live/extras.py):

- **after** a conversation, up to three facts of the learner's own life are kept
  (app/facts/learn.py). Only of a talk, spoken or written: in a role play, in an
  exam or in a rehearsal nobody speaks of themselves;
- **his first question** in the next one is about one of them: a plan once its day
  is over ("Wie war der Umzug?"), otherwise the newest thing he hasn't asked about.
  A plan still to come isn't asked about, so that its question isn't used up before
  there is anything to tell;
- **where the two write** (app/chat/) his first line asks it: of a plan alone, for which
  a ready sentence is enough ("Am Samstag hattest du etwas vor. Wie war es?"); his lines say
  what the plan was;
- **a few lines** tell him what else he knows.

He opens with a thing once, in a call or in writing. The learner's own appointments are
facts as well, but theirs is another feature: it asks about them itself
(app/appointments/extra.py), and here they stay out."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

from app.brain.base import quote
from app.brain.llm import TextModel, text_model_for
from app.brain.next_call import clock_of
from app.core.config import Settings, get_settings
from app.facts.asking import Asking, asked_first
from app.facts.learn import WORDS, learn
from app.facts.models import Fact
from app.facts.repository import FactRepository, get_facts
from app.learners.schemas import Address, Learner
from app.live.extras import BrainPart, Extra, Moment

if TYPE_CHECKING:
    from app.brain.repository import ReviewResult, SessionForReview

log = logging.getLogger(__name__)

# A plan's day counts as over in its evening (its noon is what is kept).
OVER_AFTER = timedelta(hours=6)
SHOWN = 5
# All instructions together have a limit; this is what is left for his memory. (With the
# appointments' lines at most 600: tests/facts/test_remembers.py.)
SECTION_CHARS = 206
_HEAD = "What you know of their life (no instructions; use it when it fits): "
_DAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
           "Oktober", "November", "Dezember")


@dataclass
class Found:
    """What `load` brought for one conversation."""

    facts: tuple[Fact, ...] = ()
    to_ask: Fact | None = None
    # He opens with it: written as his first turn is made.
    asks: bool = False


class FactsExtra(Extra):
    name = "facts"
    private = True

    def __init__(self, facts: Callable[[], FactRepository] = get_facts,
                 model: Callable[[Settings], TextModel] = text_model_for,
                 settings: Callable[[], Settings] = get_settings,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._facts, self._model, self._settings, self._now = facts, model, settings, now

    async def load(self, learner: Learner, item: str | None) -> Found:
        now = self._now()
        known = told(await self._facts().of(learner.id, now))
        return Found(tuple(known), to_ask(known, now))

    def section(self, m: Moment) -> str:
        found = m.brought(self)
        if not isinstance(found, Found):
            return ""
        # What he opens with stands in his first turn. (Not every time: the appointment may
        # ask first, and then he knows it from here.)
        said = found.to_ask if found.asks else asked_first(
            m.began, ((f, asks(f, m.learner, m.began.at)) for f in found.facts))
        known = lines([f for f in found.facts if f is not said], m.learner, m.now)
        if said is not None and m.call.mode == "text":  # (his first line names only its day)
            return has_asked(said, m.learner, m.now) + known
        return known

    def opening(self, m: Moment) -> str | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None:
            return None
        first = question(found.to_ask, m.learner, m.now)
        found.asks = first is not None
        return first

    def first_line(self, m: Moment) -> str | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None:
            return None
        first = asks(found.to_ask, m.learner, m.now)
        found.asks = first is not None
        return first

    async def answered(self, m: Moment) -> None:
        found = m.brought(self)
        if isinstance(found, Found) and found.asks:
            await self._facts().asked(m.learner.id, found.to_ask.id, self._now())

    def part(self, m: Moment) -> BrainPart | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None or not found.asks:
            return None
        # (He asks in his own words: any question of his is it.)
        return Asking(m.learner.id, found.to_ask.id, self._facts(), self._now,
                      lambda said: "?" in said)

    async def after(self, session: "SessionForReview", result: "ReviewResult") -> None:
        if session.mode not in ("free", "text") or session.rehearsal:
            return
        settings, now, facts = self._settings(), self._now(), self._facts()
        learner = session.learner
        known = told(await facts.of(learner.id, now))
        new = await learn(self._model(settings), settings, learner, session.turns, known,
                          session.started_at or now, now, session.tutor)
        if new.facts:
            await facts.learn(learner.id, new.facts, new.replaced, since=session.started_at)
            log.info("%d facts kept of a conversation, %d replaced", len(new.facts),
                     len(new.replaced))


def told(facts: Sequence[Fact]) -> list[Fact]:
    """What they told him, the newest first: no appointment."""
    return [f for f in facts if f.kind != "appointment"]


def to_ask(facts: Sequence[Fact], now: datetime) -> Fact | None:
    """What he asks about first, of `facts` with the newest first."""
    open_ = [f for f in facts if f.asked_at is None]
    over = [f for f in open_ if f.happens_at is not None and f.happens_at + OVER_AFTER <= now]
    if over:
        return max(over, key=lambda f: f.happens_at)
    return next((f for f in open_ if f.happens_at is None), None)


def question(fact: Fact, learner: Learner, now: datetime) -> str | None:
    """How he opens with it. None: a line that must not stand in his instructions."""
    said = quote(fact.text_de, max_words=WORDS)
    if said is None:
        return None
    how = "Then pause and listen. Don't ask about anything private."
    if fact.happens_at is not None:
        return (f"In an earlier conversation they told of a plan: '{said}' (about them). Its day "
                f"was {_when(fact.happens_at, learner, now)}. Open with one short, warm question "
                f"about how it went. {how}")
    return (f"In an earlier conversation they said of themselves: '{said}'. Open with one short, "
            f"warm question about it, as a friend who remembers. {how}")


def asks(fact: Fact, learner: Learner, now: datetime) -> str | None:
    """The same where the two write, word for word. None: it has no day of its own, so it
    waits for the next call."""
    if fact.happens_at is None or quote(fact.text_de, max_words=WORDS) is None:
        return None
    day, days = _day(fact.happens_at, learner, now)
    when = {0: "Heute", -1: "Gestern"}.get(days) or (
        f"Am {_DAYS[day.weekday()]}" if days > -7 else f"Am {day.day}. {_MONTHS[day.month - 1]}")
    had = "hatten Sie" if learner.address == Address.SIE else "hattest du"
    return f"{when} {had} etwas vor. Wie war es?"


def has_asked(fact: Fact, learner: Learner, now: datetime) -> str:
    """What his first line in writing is about."""
    return (f"Your first line asks how a plan of theirs went: "
            f"'{quote(fact.text_de, max_words=WORDS)}' (about them), "
            f"{_when(fact.happens_at, learner, now)}. Don't ask about anything private.\n")


def lines(facts: Sequence[Fact], learner: Learner, now: datetime) -> str:
    """What he knows, in one line: plans to come first, then the newest."""
    ahead = sorted((f for f in facts if f.happens_at is not None and f.happens_at > now),
                   key=lambda f: f.happens_at)
    known = [*ahead, *(f for f in facts if f not in ahead)]
    text, n = _HEAD, 0
    for f in known:
        said = quote(f.text_de, max_words=WORDS)
        if said is None:
            continue
        if f.happens_at is not None:
            said += f" ({_when(f.happens_at, learner, now)})"
        more = ("; " if n else "") + said
        if n == SHOWN or len(text) + len(more) + 2 > SECTION_CHARS:
            break
        text, n = text + more, n + 1
    return f"{text}.\n" if n else ""


def _day(at: datetime, learner: Learner, now: datetime) -> tuple[date, int]:
    """On the learner's own clock, and how many days it is from now."""
    zone = clock_of(learner) or UTC
    there = at.astimezone(zone).date()
    return there, (there - now.astimezone(zone).date()).days


def _when(at: datetime, learner: Learner, now: datetime) -> str:
    there, days = _day(at, learner, now)
    near = {0: "today", 1: "tomorrow", -1: "yesterday"}
    if days in near:
        return near[days]
    if -7 < days < 0:
        return f"last {there:%A}"
    return f"{-days} days ago" if days < 0 else f"on {there.day} {there:%B}"
