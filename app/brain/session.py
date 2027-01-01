"""The brain of one live session, and how the route gets one.

`LiveSessionBrain` sees every frame GPT-Live sends. It keeps its own
transcript (numbered like the recorder's, because both see the same frames),
answers delegations through the desk, has each finished exchange analysed
(one at a time) for mistakes and words, writes the findings every few
seconds, sends `tutor.*` events to the app, whispers to Nico when the coach
says so (BRAIN_WHISPERS), and logs how full GPT-Live's context is getting.
All of its work runs in its own tasks, stopped when the relay ends; nothing
it does can end the conversation."""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol, TypeVar
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends

from app.brain.base import (
    OUR_PREFIX,
    FallbackBrain,
    LiveBrain,
    Note,
    SendApp,
    SendEvent,
    Tasks,
    client_delegation,
    parse,
    refused_event_id,
    thinking,
)
from app.brain import next_call
from app.brain.analyzer import Analysis, analyze, findings_of, word_row
from app.brain.catalog import OTHER, describe
from app.brain.coach import (
    CoachRules,
    CoachState,
    Whisper,
    next_whisper,
    says_too_easy,
    why_silent,
)
from app.brain.desk import DelegationDesk, DeskTiming, said_block
from app.brain.exchanges import Exchange, exchanges, uncovered_part
from app.brain.llm import TextModel, text_model_for
from app.brain.memory import UNLOADED, LearnerMemory, Today, WordMemory
from app.brain.new_words import how_new, only_new
from app.brain.repository import MemoryRepository, get_memory_repo
from app.brain.slower import SlowerPlease
from app.core.config import Settings, get_settings
from app.core.course import learns_rules
from app.learners.missed_calls import is_kept
from app.learners.schemas import History, Learner
from app.live.call import CallSpec
from app.live.extras import BrainPart
from app.live.guard import WIND_DOWN_BEFORE
from app.numbers.events import note as count
from app.sessions.transcript import SessionLog, Turn
from app.watch.reports import report

log = logging.getLogger(__name__)

T = TypeVar("T")

# How much of GPT-Live's context is used before we write it down.
_RATIO_MARKS = (0.5, 0.75, 0.9)

# The question for the next call, written as soon as it is set (a phone may be
# locked the moment they hang up), and again after this many exchanges more.
_ASK_AGAIN_AFTER = 4
_QUESTIONS = 5  # at most, per conversation
_QUESTION_TURNS = 40

# Where a word that had its card stands among a turn's: never in the place of one that the
# model finds in that turn.
_CARD_ROWS = 100

# What goes on after its call has ended (`_finish_the_wish`): the loop itself
# holds a task only weakly.
_LATE: set[asyncio.Task] = set()


async def _nobody(event: dict) -> None:
    """Where the brain's events go once both have hung up."""


@dataclass(frozen=True)
class NextCalls:
    """The app can set the tutor's next call. `minutes_back`: when the learner's
    live minutes come back, if this conversation can use up what is left."""

    minutes_back: datetime | None = None


@dataclass(frozen=True)
class AnalysisTiming:
    tick: float = 0.5  # how often the tracker looks for finished exchanges
    reply_wait: float = 4.0  # analyse this long after the learner stops
    backchannel_wait: float = 10.0  # ... or this long, if he has only said "Mhm"
    flush_every: float = 5.0  # findings to the database
    max_analyses: int = 150  # per session; the review does the rest


class LiveSessionBrain:
    def __init__(
        self,
        *,
        learner: Learner,
        history: History,
        memory: LearnerMemory,
        session_id: UUID | None,
        repo: MemoryRepository,
        model: TextModel,
        settings: Settings,
        timing: DeskTiming = DeskTiming(),
        analysis: AnalysisTiming = AnalysisTiming(),
        coach: CoachRules = CoachRules(),
        clock: Callable[[], float] = time.monotonic,
        mission: bool = False,
        calls: NextCalls | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        call: CallSpec | None = None,
        parts: Sequence[BrainPart] = (),
    ) -> None:
        self.learner = learner
        self.calls = calls
        self.now = now
        self.next_call: datetime | None = None
        self._asked_at: int | None = None  # exchanges when its question was written
        self._questions = 0
        # A unit's Sprechzeit (the course): its whispers keep to the role play.
        self.mission = call.scripted if call is not None else mission
        self.call = call or CallSpec()
        # The extras' work in this call (app/live/extras.py), and what every call has.
        self.parts: list[BrainPart] = [SlowerPlease(), *parts]
        self.history = history
        self.memory = memory
        self.session_id = session_id
        self.repo = repo
        self.model = model
        self.settings = settings
        self.timing = timing
        self.analysis = analysis
        self.clock = clock
        self.log = SessionLog()
        self.turns: list[Turn] = []
        self.today = Today()
        self.analysed: list[dict] = []  # one entry per exchange looked at
        self._closed_at: dict[int, float] = {}  # learner turn seq -> when it closed
        self._covered: set[int] = set()  # learner turns queued or passed over
        self._queue: asyncio.Queue[Exchange] | None = None
        self._pending: list = []  # findings not yet written
        self._kept: set[str] = set()  # the lemmas kept of this call
        self.coach_rules = coach
        self.coach = CoachState()
        self.whispers: list[dict] = []  # what was whispered, for the probe and logs
        self.noted_at: float | None = None  # when the last silent note went out
        self._began: float | None = None
        self.tasks = Tasks("brain")
        self._delegations: set[asyncio.Task] = set()  # being answered
        self._writing: asyncio.Task | None = None  # the next call's question
        self.desk: DelegationDesk | None = None
        self.usage_ratio: float | None = None
        self._send: SendEvent | None = None
        self._send_app: SendApp | None = None
        self._note: Note = lambda text: None
        self._marks = list(_RATIO_MARKS)

    # ---- What the relay calls --------------------------------------------

    def attach(self, send: SendEvent, send_app: SendApp, note: Note) -> None:
        self._send, self._send_app, self._note = send, send_app, note
        self._began = self.clock()
        self.tasks = Tasks("brain", note)
        if is_kept(self.history.call_at, self.now()):
            count(self.learner.id, "call.kept")
        self.desk = DelegationDesk(
            learner=self.learner, history=self.history, memory=self.memory,
            today=self.today, repo=self.repo, model=self.model, settings=self.settings,
            session_id=self.session_id, context=self.question, send=send,
            send_app=self.to_app, timing=self.timing, clock=self.clock,
            plan_call=self.plan_call if self.calls is not None else None,
        )
        for part in list(self.parts):
            self._part(part, lambda p: p.attach(self))
        self._queue = asyncio.Queue()
        self.tasks.spawn(self._track(), "exchange tracker")
        self.tasks.spawn(self._analyse(), "analyzer")
        if self.session_id is not None:
            self.tasks.spawn(self._flush_loop(), "findings flush")

    def observe(self, raw: str) -> None:
        # First, so that whatever fails below, our turn numbers keep matching
        # the recorder's.
        self.log.observe(raw)
        if self.desk is None:
            return
        self._take()
        for part in list(self.parts):
            self._part(part, lambda p: p.heard(raw))
        if '"session.delegation.created"' in raw:
            event = parse(raw)
            did = client_delegation(event) if event else None
            if did and self.desk.is_new(did):
                task = self.tasks.spawn(self.desk.handle(did), "delegation answer")
                if task is not None:
                    self._delegations.add(task)
                    task.add_done_callback(self._delegations.discard)
        elif '"error"' in raw and f'"{OUR_PREFIX}' in raw:
            event = parse(raw)
            ours = refused_event_id(event) if event else None
            if ours:
                self._note(f"BRAIN event {ours} refused: {raw[:300]}")
                self.tasks.spawn(self.desk.on_refusal(ours), "follow-up")
        elif '"session.thinking.appended"' in raw:
            self.noted_at = self.clock()  # whoever sent it: the guard has notes, too
        elif '"session.usage.updated"' in raw:
            self._usage(raw)

    def on_app(self, event: dict) -> None:
        for part in list(self.parts):
            self._part(part, lambda p: p.on_app(event))

    def _part(self, part: BrainPart, do: Callable[[BrainPart], T]) -> T | None:
        """A part that fails is left out for the rest of this call."""
        try:
            return do(part)
        except Exception as e:
            self.parts.remove(part)
            log.warning("%s failed; left out of this call", type(part).__name__, exc_info=True)
            self._note(f"BRAIN PART FAILED {type(part).__name__} {e!r}")
            return None

    async def detach(self) -> None:
        """Stops the brain's work, then writes the findings it already has
        (a moment at most; the review analyses whatever is missing). A wish
        for the next call goes on by itself."""
        begun, unheard = self._open_wish()
        if begun or unheard:
            # Nobody listens any more; the app asks for the call afterwards.
            self._send = self._send_app = self.desk.send = _nobody
            late = asyncio.create_task(self._finish_the_wish(begun, unheard))
            _LATE.add(late)
            late.add_done_callback(_LATE.discard)
        await self.tasks.close(timeout=0.5, spare=begun)
        try:
            await asyncio.wait_for(self.flush(), 1.5)
        except TimeoutError:
            log.warning("session %s: last findings not written in time", self.session_id)

    # ---- For the desk ------------------------------------------------------

    def _take(self) -> None:
        new = self.log.transcript.take_completed()
        if new:
            now = self.clock()
            for turn in new:
                if turn.speaker == "learner":
                    self._closed_at[turn.seq] = now
            self.turns.extend(new)

    def question(self) -> tuple[str, list[Turn], int | None]:
        """The learner's latest words (fragments split by a "Mhm" from him
        joined up), the last few turns, and the question's turn number."""
        self._take()
        current = self.log.transcript.peek()
        turns = [*self.turns[-5:], *([current] if current else [])]
        parts: list[Turn] = []
        for t in reversed(turns):
            if t.speaker == "learner":
                parts.insert(0, t)
            elif parts and len(t.text.split()) > 2:
                break  # a real answer from him: the question is complete
        if not parts:
            return "", turns[-5:], None
        return " ".join(p.text for p in parts), turns[-5:], parts[-1].seq

    def recent(self, turns: int = 10) -> list[Turn]:
        """The last few turns, with the one being spoken (for the parts)."""
        self._take()
        current = self.log.transcript.peek()
        return [*self.turns[-turns:], *([current] if current else [])]

    def _talk(self) -> list[Turn]:
        return self.recent(len(self.turns) or 1)

    def how_new(self, word: WordMemory) -> str | None:
        """Whether a word is new to them by now, and if they asked for it (for the parts;
        app/brain/new_words.py)."""
        return how_new(word, self._talk())

    async def to_tutor(self, event: dict) -> str | None:
        """One of our events for GPT-Live (for the parts); None: he has gone."""
        if event["type"] == "session.thinking.append":
            self.noted_at = self.clock()
        return await self._send(event) if self._send is not None else None

    @property
    def nearly_over(self) -> bool:
        """The call's last moments: the guard tells him how to end it then
        (app/live/guard.py), and nobody else asks anything of him."""
        return (self.call.seconds is not None and self._began is not None
                and self.clock() - self._began >= self.call.seconds - WIND_DOWN_BEFORE - 10)

    def may_note(self, gap: float) -> bool:
        """Whether a silent note may go out that can as well wait: none while the desk
        answers him, none so soon after another one, and none at the very end."""
        return (self.desk is not None and not self.desk.busy and not self.nearly_over
                and (self.noted_at is None or self.clock() - self.noted_at >= gap))

    def note_to_tutor(self, text: str, what: str) -> None:
        """A silent note (for the parts), counted from now on and not only once it is sent."""
        self.noted_at = self.clock()
        self.tasks.spawn(self.to_tutor(thinking(None, text)), what)

    async def to_app(self, event: dict) -> None:
        if self.settings.brain_app_events and self._send_app is not None:
            await self._send_app(event)

    # ---- The next call --------------------------------------------------------

    async def plan_call(self, wish: next_call.CallTime | None, cancel: bool) -> str:
        """Sets the next call to the time they said, or cancels it; what the
        tutor hears of it. Kept first: he promises nothing that isn't."""
        assert self.calls is not None and self._send_app is not None
        now, zone = self.now(), next_call.clock_of(self.learner)
        wished = None
        if cancel:
            at = None
        elif zone is None:
            return next_call.NO_CLOCK
        else:
            at = next_call.time_of(wish, now, zone)
            if isinstance(at, str):
                return at
            wished, at = at, self._with_minutes(at, zone)
        try:
            await self.repo.plan_call(self.learner.id, self.session_id, at, now)
        except Exception:
            log.warning("could not keep the next call", exc_info=True)
            return next_call.NOT_KEPT
        self.next_call = at
        await self._send_app(next_call.event(at))
        if at is None:
            return next_call.CANCELLED
        count(self.learner.id, "call.agreed")
        self._questions = 0
        self._ask_for_question()
        return next_call.set_text(self.learner.display_name or "the learner", at, now, zone,
                                  self.calls.minutes_back, wished)

    def _with_minutes(self, at: datetime, zone: ZoneInfo) -> datetime:
        """`at`, or with the week's minutes nearly used up by this call the same time of day
        once there are new ones. Earlier in the call it stays as they wish: there may be
        minutes left by then."""
        back, seconds = self.calls.minutes_back, self.call.seconds
        if back is None or at >= back or seconds is None or self._began is None:
            return at
        left = seconds - (self.clock() - self._began)
        return next_call.once_back(at, back, zone) if left < next_call.MINUTES_GONE else at

    def _open_wish(self) -> tuple[set[asyncio.Task], bool]:
        """They hung up on a wish for the next call ("Ruf mich morgen um sechs
        an, tschüss!"): the work begun on it, and whether it was never begun,
        because the tutor hadn't passed it on yet."""
        if self.calls is None or self.desk is None or self._send_app is None:
            return set(), False
        writing = self._writing
        begun = {writing} if writing is not None and not writing.done() else set()
        said, recent, seq = self.question()
        talk = " ".join([said, *(t.text for t in recent[-3:])])
        if not (next_call.about_a_call(said)
                or (self.next_call is None and next_call.about_a_call(talk))):
            return begun, False
        if self._delegations:
            return begun | self._delegations, False
        return begun, seq is not None and not self.desk.answered(seq)

    async def _finish_the_wish(self, begun: set[asyncio.Task], unheard: bool) -> None:
        """After the call: the wish is understood and kept as in the call, and
        its question written. `GET /v1/me/next-call` has it then."""
        try:
            if begun:
                await asyncio.wait(begun)
            if unheard:
                await self.desk.handle("after the call")
            if self.next_call is not None and self._questions == 0:
                await self._write_question()
        except Exception:
            log.warning("a wish for the next call was lost at the end", exc_info=True)

    async def _write_question(self) -> None:
        at, zone = self.next_call, next_call.clock_of(self.learner)
        if at is None or zone is None or self._send_app is None:
            return
        self._asked_at = self.today.exchanges
        self._questions += 1
        tutor = self.learner.tutor
        now_said = self.log.transcript.peek()  # the wish itself, still being spoken
        turns = [*self.turns, *([now_said] if now_said else [])]
        r = await self.model.parse(
            next_call.CallQuestion, model=self.settings.brain_model,
            instructions=next_call.question_prompt(tutor, self.learner, at, self.now(), zone),
            input=said_block(turns[-_QUESTION_TURNS:], tutor),
            effort="none", timeout=8.0, cache_key=f"{tutor.id}-brain-next-call",
        )
        question = next_call.question_of(r.value)
        if question is None or self.next_call != at:  # none, or moved meanwhile
            return
        await self._send_app(next_call.event(at, question))
        await self.repo.call_question(self.session_id, question[0])

    def _ask_again(self) -> None:
        """They went on talking after the call was set: the question may have
        a better answer in what came since."""
        if (self.next_call is not None and self._asked_at is not None
                and self._questions < _QUESTIONS
                and self.today.exchanges - self._asked_at >= _ASK_AGAIN_AFTER):
            self._ask_for_question()

    def _ask_for_question(self) -> None:
        self._writing = self.tasks.spawn(self._write_question(), "next call's question")

    # ---- Exchanges and their analysis -------------------------------------

    async def _track(self) -> None:
        while True:
            await asyncio.sleep(self.analysis.tick)
            self.queue_ready()

    def queue_ready(self) -> None:
        """Queues every exchange that is over: the learner has stopped, and
        Nico has replied (or had time to start: his correction is usually in
        his first sentence, and his words arrive ahead of his voice)."""
        assert self._queue is not None
        self._take()
        now = self.clock()
        for ex in exchanges(self.turns, self.log.transcript.peek()):
            if ex.learner_open:
                continue
            # Usually all of it; after a long "Mhm", only what the learner added.
            part = uncovered_part(ex, self._covered)
            if part is None:
                continue
            if not ex.reply_closed:
                stopped = self._closed_at.get(ex.last_seq)
                if stopped is None:
                    continue
                wait = (self.analysis.backchannel_wait
                        if len(ex.reply.split()) <= 2 else self.analysis.reply_wait)
                if now - stopped < wait:
                    continue
            self._covered.update(part.seqs)
            if not part.worth_analysing:
                continue
            if len(self.analysed) + self._queue.qsize() >= self.analysis.max_analyses:
                self.analysed.append({"seq": part.seq, "skipped": "session cap"})
                report("found", seq=part.seq, seqs=part.seqs,
                       failed=f"only {self.analysis.max_analyses} are checked in a call")
                continue
            self._queue.put_nowait(part)

    async def _analyse(self) -> None:
        """One exchange at a time, in order."""
        assert self._queue is not None
        while True:
            ex = await self._queue.get()
            try:
                result = await analyze(self.model, self.settings, self.learner, ex,
                                       self._known(), watched=self._watched)
            except Exception as e:
                # Only this exchange's findings are lost; the review retries it.
                log.warning("analysis of turn %s failed: %r", ex.seq, e)
                self.analysed.append({"seq": ex.seq, "failed": repr(e)})
                report("found", seq=ex.seq, seqs=ex.seqs, failed=repr(e))
                continue
            self._apply(result)

    @property
    def _watched(self) -> tuple[str, ...]:
        """Where the rules are learnt, every pattern of theirs, not only the few the
        prompt names: a rule can only be mastered if its correct uses are seen."""
        return self.memory.watched if learns_rules(self.settings, self.learner) else ()

    @property
    def _shown(self) -> list[str]:
        """The few the prompt names."""
        return [p.key for p in (*self.memory.patterns, *self.memory.improving)]

    def _asked(self) -> list[str]:
        """What a correct use was always looked for: the tutor's few and
        today's. The old count goes by these alone (app/brain/mastery.py)."""
        return [*self._shown, *self.today.slips]

    def _known(self) -> list[str]:
        """Patterns worth checking for a correct use."""
        return list(dict.fromkeys([*self._shown, *self._watched, *self.today.slips]))

    def _apply(self, a: Analysis) -> None:
        listed = [w.lemma for w in a.words]
        a.words = only_new(a.words, [t for t in self._talk()
                                     if t.seq <= a.exchange.last_seq + 1])
        used = [w for w in listed if all(w != new.lemma for new in a.words)]
        for part in list(self.parts):
            a = self._part(part, lambda p, a=a: p.analysed(a)) or a
        today, only_watched = self.today, set(self._watched) - set(self._asked())
        today.exchanges += 1
        today.spoke(a.level)
        today.too_easy = today.too_easy or says_too_easy(a.exchange.learner)
        for m in a.sure:
            today.slip(m.key, m.example)
        for key in a.right:
            today.right(key)
        kept = [w for w in a.words if self._keep(w)]
        if self.session_id is not None:
            self._pending.extend(findings_of(replace(a, words=kept), only_watched=only_watched))
        self.analysed.append({
            "seq": a.exchange.seq, "seqs": list(a.exchange.seqs),
            "mistakes": [(m.key, m.confidence, m.said, m.correct, m.tutor_corrected)
                         for m in a.mistakes],
            "right": a.right, "words": [w.lemma for w in a.words], "level": a.level,
            "seconds": round(a.seconds, 2),
            "cost_usd": a.usage.cost_usd if a.usage else None,
        })
        report("found", lambda: {
            "seq": a.exchange.seq, "seqs": a.exchange.seqs, "level": a.level,
            "doubt": a.asr_doubt, "s": a.seconds, "words": [w.lemma for w in a.words],
            "not_new": used,
            "right": [describe(key) for key in a.right],
            "mistakes": [{"key": m.key, "about": describe(m.key), "said": m.said,
                          "correct": m.correct, "sure": m.confidence,
                          "fixed": m.tutor_corrected} for m in a.mistakes]})
        for m in a.sure:
            if m.key != OTHER:
                self.tasks.spawn(self.to_app({
                    "type": "tutor.correction", "turn_seq": a.exchange.seq,
                    "said": m.said, "correct": m.correct, "pattern_key": m.key,
                    "description": describe(m.key), "confidence": round(m.confidence, 2),
                    "tutor_corrected": m.tutor_corrected,
                }), "app event")
        for w in kept:
            self._show(w)
        self._ask_again()
        if self.settings.brain_whispers:
            self._coach(a)

    # ---- New words ------------------------------------------------------------

    def card(self, seq: int, word: WordMemory) -> None:
        """A word's card, the moment it is explained (app/brain/table.py), in turn `seq`.
        From then on the word is theirs, whether the small model lists it as well or not."""
        if self._keep(word) and self.session_id is not None:
            self._pending.append(word_row(seq, _CARD_ROWS + len(self._kept), word, None))
        self._show(word)

    def _keep(self, word: WordMemory) -> bool:
        """Each word is kept once in a call; whether this is the time."""
        if word.lemma in self._kept:
            return False
        self._kept.add(word.lemma)
        self.today.met(word)
        return True

    def _show(self, w: WordMemory) -> None:
        self.tasks.spawn(self.to_app({
            "type": "tutor.word", "lemma": w.lemma, "article": w.article,
            "gloss": w.gloss, "source": w.source,
        }), "app event")

    # ---- Whispers ------------------------------------------------------------

    def _coach(self, a: Analysis) -> None:
        if self.desk is None or self.desk.busy or self.nearly_over:
            report("coach", seq=a.exchange.seq, silent="the call is nearly over"
                   if self.nearly_over else "something is being looked up")
            return
        now = self.clock()
        if self.noted_at is not None:  # another's note: the coach keeps its distance, too
            self.coach.last_at = max(self.coach.last_at or 0.0, self.noted_at)
        whisper = next_whisper(a, learner=self.learner, memory=self.memory,
                               today=self.today, state=self.coach, now=now,
                               rules=self.coach_rules, mission=self.mission)
        if whisper is not None:
            self.coach.record(whisper, now)
            self.tasks.spawn(self._whisper(whisper), "whisper")
        else:
            report("coach", lambda: {"seq": a.exchange.seq, "silent": why_silent(
                a, learner=self.learner, state=self.coach, now=now, rules=self.coach_rules)})

    async def _whisper(self, w: Whisper) -> None:
        # Checked again: a delegation may have come in since.
        if self.desk is None or self.desk.busy or self._send is None:
            self.whispers.append({"kind": w.kind, "key": w.key, "held": "desk busy"})
            return
        event_id = await self.to_tutor(thinking(None, w.text))
        self.whispers.append({"kind": w.kind, "key": w.key, "text": w.text,
                              "event_id": event_id, "at": self.clock()})
        self._note(f"BRAIN whisper {event_id}: {w.text}")

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self.analysis.flush_every)
            await self.flush()

    async def flush(self) -> None:
        if not self._pending or self.session_id is None:
            return
        batch = list(self._pending)
        try:
            await self.repo.add_findings(self.session_id, self.learner.id, batch)
        except Exception as e:
            log.warning("session %s: findings not written, will retry", self.session_id,
                        exc_info=True)
            report("saved", what="findings", ok=False, error=repr(e))
            return
        del self._pending[: len(batch)]
        report("saved", what="findings", ok=True, count=len(batch))

    # ---- Housekeeping ------------------------------------------------------

    def _usage(self, raw: str) -> None:
        event = parse(raw)
        if not event:
            return
        usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
        window = event.get("context_window") or usage.get("context_window") or {}
        ratio = window.get("usage_ratio") if isinstance(window, dict) else None
        if not isinstance(ratio, int | float):
            return
        self.usage_ratio = float(ratio)
        while self._marks and ratio >= self._marks[0]:
            mark = self._marks.pop(0)
            log.info("live session context %.0f%% full (%.3f)", mark * 100, ratio)
            self._note(f"BRAIN context window {ratio:.3f} used")


# ---- How the route gets a brain ------------------------------------------------

class BrainFactory(Protocol):
    def __call__(
        self,
        *,
        learner: Learner,
        history: History,
        memory: Any,
        session_id: UUID | None,
        call: CallSpec = CallSpec(),
        calls: NextCalls | None = None,
        parts: Sequence[BrainPart] = (),
    ) -> LiveBrain: ...


def _fallback_only(**_: object) -> LiveBrain:
    return FallbackBrain()


def get_brain_factory(
    settings: Annotated[Settings, Depends(get_settings)],
    memories: Annotated[MemoryRepository, Depends(get_memory_repo)],
) -> BrainFactory:
    """With BRAIN_ENABLED off, only the fallback: every delegation still gets
    an answer, from no model and no database."""
    if not settings.brain_enabled:
        return _fallback_only
    model = text_model_for(settings)

    def build(*, learner: Learner, history: History, memory: Any,
              session_id: UUID | None, call: CallSpec = CallSpec(),
              calls: NextCalls | None = None,
              parts: Sequence[BrainPart] = ()) -> LiveBrain:
        return LiveSessionBrain(
            learner=learner, history=history,
            memory=memory if isinstance(memory, LearnerMemory) else UNLOADED,
            session_id=session_id, repo=memories, model=model, settings=settings,
            call=call, calls=calls, parts=parts,
        )

    return build
