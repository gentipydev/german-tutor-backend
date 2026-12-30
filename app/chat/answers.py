"""One message, from the phone to the tutor's answer on it.

The answer is written by work of its own (`Jobs`), not by the request: a phone that
loses its connection, or asks again with the same key, finds the same answer. What
happens is told as events, and whoever listens gets all of them, from the first:

- `delta` {text}: a piece of the answer, as it is written.
- `done` {message, answer, left}: both are stored; `answer.text` is what counts.
- `marks` {conversation, seq, marks}: the message's corrections, a moment later. None
  come if the analyzer failed: the review finds them then (app/brain/review.py).
- `error` {again}: nothing was stored. Sent again with the same key, it is tried again.

One message at a time per learner, until its answer is stored. This is in the memory of
one server process; the key in the database (app/chat/repository.py) keeps a message
from counting twice whatever happens to it."""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar
from uuid import UUID, uuid4

from app.brain.analyzer import analyze, findings_of
from app.brain.exchanges import Exchange
from app.brain.llm import ModelFailed, ModelRefused, TextModel, WritingModel
from app.brain.new_words import only_new
from app.brain.repository import MemoryRepository
from app.chat.models import Kept, Line, Talk
from app.chat.repository import ChatRepository, NewLines
from app.chat.script import (
    Opening,
    answer_of,
    messages_for,
    opening_asking,
    opening_for,
    opening_named,
    prompt_for,
    rather_not,
    told,
)
from app.core.config import Settings
from app.core.features import is_on
from app.core.idempotency import Idem
from app.learners.repository import LearnerRepository
from app.learners.schemas import CefrLevel, Corrections, History, Learner
from app.live.call import CallSpec
from app.live.extras import Extra, Extras, Moment, safely
from app.notebook.repository import FindingRow, TurnRow
from app.notebook.rules import marks_of, shown_mistakes
from app.notebook.schemas import Mark
from app.numbers.events import note
from app.sessions.allowance import CallLog, allowance_for, week_of
from app.tutor.persona import life_of

log = logging.getLogger(__name__)
T = TypeVar("T")

WITHIN = 45.0  # seconds for an answer
LOAD_WITHIN = 3.0  # for what he knows of them; without it he writes all the same
MARKS_WITHIN = 20.0
MAX_TOKENS = 1500  # the model's thinking included
MIN_WORDS = 2  # "der Auto" is certain in writing


@dataclass(frozen=True)
class Event:
    name: str
    data: dict[str, Any]


class Answering:
    """The answer to one message, while it is written."""

    def __init__(self, key: str) -> None:
        self.key = key
        self.over = False
        self._events: list[Event] = []
        self._news = asyncio.Event()

    def tell(self, name: str, **data: Any) -> None:
        self._events.append(Event(name, data))
        self._wake()

    def close(self) -> None:
        self.over = True
        self._wake()

    def _wake(self) -> None:
        self._news.set()
        self._news = asyncio.Event()

    async def listen(self) -> AsyncIterator[Event]:
        told = 0
        while True:
            news = self._news
            while told < len(self._events):
                told += 1
                yield self._events[told - 1]
            if self.over and told == len(self._events):
                return
            if news is self._news:
                await news.wait()


class Busy(Exception):
    """Another message of this learner's is being answered."""


class Answers:
    """Who is being answered right now, in this server process."""

    def __init__(self) -> None:
        self._running: dict[UUID, Answering] = {}

    def begin(self, learner_id: UUID, key: str) -> tuple[Answering, bool]:
        """The answer to the message with this key, and whether it is a new one."""
        running = self._running.get(learner_id)
        if running is None:
            running = self._running[learner_id] = Answering(key)
            return running, True
        if running.key != key:
            raise Busy
        return running, False

    def free(self, learner_id: UUID, answering: Answering) -> None:
        """The learner may send the next one; whoever listens still does."""
        if self._running.get(learner_id) is answering:
            del self._running[learner_id]


_answers = Answers()


def get_answers() -> Answers:
    return _answers


class TooMany(Exception):
    """The day's messages are written."""


@dataclass(frozen=True)
class Asked:
    """A message as the learner sent it."""

    text: str
    idem: Idem
    opening: str | None = None


@dataclass
class Writer:
    """Answers a learner's message. `prepare` says what it goes by, or raises;
    `answer` does the rest, tells what happens, and never raises."""

    settings: Settings
    chats: ChatRepository
    learners: LearnerRepository
    memories: MemoryRepository
    calls: CallLog
    model: WritingModel
    checker: TextModel
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # What features know of the learner (app/live/extras.py): here as in a call.
    extras: Extras = ()

    async def prepare(self, learner: Learner, asked: Asked) -> "Plan":
        if (kept := await self.chats.kept(asked.idem)) is not None:
            return Plan(asked, self.now(), kept=kept)
        now = self.now()
        left = await self.left(learner, now)
        if left <= 0:
            raise TooMany
        talk = await self.chats.open(learner.id)
        quiet = timedelta(hours=self.settings.chat_quiet_hours)
        extras = self._on(learner)
        if talk is not None and not talk.quiet_since(now, quiet) and talk.tutor == learner.tutor:
            theirs = [e for e in extras if e.private]
            brought = await asyncio.gather(
                *(_within(e.load(learner, None), None) for e in theirs))
            m = replace(_moment(learner, now, theirs, brought), began=talk.began)
            return Plan(asked, now, talk=talk, told=told(talk.instructions, life_of(theirs, m)),
                        left=left)
        history, memory, *brought = await asyncio.gather(
            _within(self.learners.history(learner.id), History(loaded=False)),
            _within(self.memories.load(learner.id), None),
            *(_within(e.load(learner, None), None) for e in extras))
        m = _moment(learner, now, extras, brought, history, memory)
        asker = next((e for e in extras if e.name == asked.opening), None)
        first = _asks(asker, m) if asker else opening_named(asked.opening, learner)
        talk = Talk(uuid4(), prompt_for(learner, history, memory, now, call=m.call,
                                        extras=extras),
                    (Line(0, "tutor", first.text, now),) if first else ())
        return Plan(asked, now, talk=talk, new=True, left=left,
                    told=told(talk.instructions, life_of(extras, m)),
                    answered=(lambda: asker.answered(m)) if asker and first else None)

    async def opening(self, learner: Learner, now: datetime) -> Opening:
        """His first line on a page where no conversation is open."""
        extras = self._on(learner)
        brought = await asyncio.gather(*(_within(e.load(learner, None), None) for e in extras))
        m = _moment(learner, now, extras, brought)
        return next((first for e in extras if (first := _asks(e, m)) is not None),
                    opening_for(learner, now))

    def _on(self, learner: Learner) -> list[Extra]:
        return [e for e in self.extras if is_on(e.name, self.settings, learner)]

    async def left(self, learner: Learner, now: datetime) -> int:
        """How many messages they may still write today, on their clock."""
        written = await self.chats.written_since(learner.id, week_of(learner, now).day_starts)
        return max(0, self.settings.chat_daily_messages - written)

    async def answer(self, learner: Learner, plan: "Plan", out: Answering,
                     stored: Callable[[], None] = lambda: None) -> None:
        """`stored` is called as soon as nothing of it can get lost any more."""
        try:
            if plan.kept is not None:
                await self._again(learner, plan.kept, out)
                return
            text = await self._write(learner, plan, out)
            opening = plan.talk.lines[0].text if plan.new and plan.talk.lines else None
            kept = await self.chats.keep(
                learner, NewLines(plan.talk, plan.now, plan.asked.text, text, opening),
                plan.asked.idem, self.now(), model=self.settings.chat_model,
                review=self.settings.brain_enabled)
        except Exception as e:
            # (No words of theirs in the log: an error's text may repeat them.)
            log.warning("a message of %s stays unanswered: %s", learner.id, type(e).__name__)
            out.tell("error", again=True)
            return
        out.tell("done", **done(kept, plan.left - 1))
        stored()
        note(learner.id, "chat.sent")
        if plan.answered is not None:
            await _within(plan.answered(), None)
        try:
            if plan.new:
                await self._note_minutes(learner)
            await self._mark(learner, plan, kept, out)
        except Exception as e:
            log.warning("a message of %s has no marks yet: %s", learner.id, type(e).__name__)

    async def _write(self, learner: Learner, plan: "Plan", out: Answering) -> str:
        """The answer, told piece by piece; tried once more if nothing came."""
        messages = messages_for(plan.talk, plan.asked.text)
        for attempt in (1, 2):
            pieces: list[str] = []
            try:
                async for piece in self.model.write(
                        model=self.settings.chat_model, instructions=plan.told,
                        messages=messages, effort="low", max_tokens=MAX_TOKENS, timeout=WITHIN,
                        cache_key=f"{plan.talk.tutor.id}-chat-{learner.id}"):
                    pieces.append(piece)
                    out.tell("delta", text=piece)
                if text := answer_of("".join(pieces)):
                    return text
                raise ModelFailed("an empty answer")
            except ModelRefused:
                return rather_not(learner)
            except Exception:
                if pieces or attempt == 2:
                    raise
        raise ModelFailed("no answer")

    async def _mark(self, learner: Learner, plan: "Plan", kept: Kept, out: Answering) -> None:
        """Checks the message and keeps what was found, as the brain does live."""
        if not self.settings.brain_enabled:
            return
        before = plan.talk.lines[-1].text if plan.talk.lines else ""
        said = Exchange(seq=kept.message.seq, seqs=(kept.message.seq,), before=before,
                        learner=kept.message.text, reply=kept.answer.text, reply_closed=True)
        if said.words < MIN_WORDS:
            return
        checked = await analyze(
            self.checker, self.settings, learner, said, [], plan.talk.tutor,
            timeout=MARKS_WITHIN, tries=1, written=True)
        checked.words = only_new(checked.words, [*plan.talk.lines, kept.message, kept.answer])
        found = findings_of(checked)
        await self.memories.add_findings(kept.session_id, learner.id, found)
        rows = [FindingRow(kept.session_id, f.turn_seq, f.ord, f.kind, f.pattern_key,
                           f.payload, f.confidence, False) for f in found]
        out.tell("marks", **marks_event(learner, kept, rows))

    async def _again(self, learner: Learner, kept: Kept, out: Answering) -> None:
        """The same message once more: what was stored."""
        out.tell("delta", text=kept.answer.text)
        out.tell("done", **done(kept, await self.left(learner, self.now())))
        shown = await self.chats.shown(learner.id, learner.tutor)
        out.tell("marks", **marks_event(
            learner, kept, [f for f in shown.findings if f.session_id == kept.session_id
                            and f.turn_seq == kept.message.seq]))

    async def _note_minutes(self, learner: Learner) -> None:
        """Whether they write because the week's minutes are used up: so we see if
        writing brings them back in the same week."""
        allowance = await _within(allowance_for(self.settings, self.calls, learner), None)
        if allowance is not None and not allowance.can_start:
            note(learner.id, "chat.minutes_used_up")


@dataclass(frozen=True)
class Plan:
    """How a message is answered: in which conversation, or from what is stored."""

    asked: Asked
    now: datetime
    talk: Talk = Talk(UUID(int=0), "")
    told: str = ""  # its prompt, with what he knows of their life now: never stored
    new: bool = False  # it begins with this message
    kept: Kept | None = None
    left: int = 0
    # It answers what a feature's first line asked: that feature is told.
    answered: Callable[[], Awaitable[None]] | None = None


def _moment(learner: Learner, now: datetime, extras: Extras, brought: Iterable[object],
            history: History = History(), memory: object = None) -> Moment:
    call = CallSpec("text", brought={e.name: b for e, b in zip(extras, brought, strict=True)})
    return Moment(learner, history, memory, call, learner.tutor, now)


def _asks(extra: Extra, m: Moment) -> Opening | None:
    asks = safely(f"{extra.name}: its first line", lambda: extra.first_line(m), None)
    return opening_asking(extra.name, asks, m.learner) if asks else None


async def _within(loading: Awaitable[T], without: T) -> T:
    try:
        return await asyncio.wait_for(loading, LOAD_WITHIN)
    except Exception:
        log.warning("writing without what couldn't be loaded", exc_info=True)
        return without


# ---- What the app is told -------------------------------------------------------------

def line_out(session_id: UUID, line: Line) -> dict[str, Any]:
    return {"conversation": str(session_id), "seq": line.seq, "speaker": line.speaker,
            "text": line.text, "at": line.at.isoformat()}


def done(kept: Kept, left: int) -> dict[str, Any]:
    return {"message": line_out(kept.session_id, kept.message),
            "answer": line_out(kept.session_id, kept.answer), "left": max(0, left)}


def marks_event(learner: Learner, kept: Kept, findings: list[FindingRow]) -> dict[str, Any]:
    marks = marks_for(learner, [TurnRow(kept.message.seq, "learner", kept.message.text)],
                      findings)
    return {"conversation": str(kept.session_id), "seq": kept.message.seq,
            "marks": [m.model_dump(mode="json") for m in marks]}


def marks_for(learner: Learner, lines: list[TurnRow], findings: list[FindingRow]) -> list[Mark]:
    """The corrections the learner sees under what they wrote in one conversation, at
    once: typed words need no review to be sure of them. (The review may still take
    one back, and it is gone then.) Those who chose to be corrected only when it
    changes the meaning see only those; the notebook has the others."""
    wrong = shown_mistakes(findings, CefrLevel(learner.level), "done")
    if learner.preferences.corrections == Corrections.LIGHT:
        wrong = [f for f in wrong if f.payload.get("blocks_meaning")]
    return marks_of(lines, findings, wrong)
