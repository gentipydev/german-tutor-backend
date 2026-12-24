"""The relay's third task for a call with limits (the course, phase 3): it
watches the clock and the learner's words, and ends the call calmly.

- **Time:** `closing` seconds before the call's limit, the tutor is told,
  in one of our marked events, to close warmly in one sentence. At the limit,
  once the tutor has finished the sentence they are in (at most `grace`
  seconds more), the app is told why the call ends (`call.end`, a message of
  ours, so it shows a calm ending, never an error) and the call is closed.
  Its reason is the plan's `ends_by`: "limit" (the call's own) or
  "allowance" (what was left of the week).
- **Idle:** the learner's time to think begins with their own last word or
  the tutor's, whichever is later: an explanation never uses it up. After
  `idle_ask` seconds of it the tutor asks once whether they are still there;
  after `idle_end` seconds the call ends with "idle". That question doesn't
  begin the time again, and nor does a tutor who goes on talking to nobody
  for longer than `idle_end`. Words from the learner do, and then the
  question may come again. While the learner's phone has lost its connection
  (app/live/line.py) nobody is asked, and after a gap they noticed it begins
  again.

It also keeps the learner's turns, for the mission's result
(app/live/mission.py). A call without limits has no guard: the relay runs
as it did before the course."""

import asyncio
import time
from collections.abc import Awaitable, Callable

from app.brain.base import instructions, parse, thinking
from app.sessions.allowance import CallPlan
from app.sessions.transcript import TranscriptAssembler

SendEvent = Callable[[dict], Awaitable[str | None]]
SendApp = Callable[[dict], Awaitable[None]]

_LEARNER = "session.input_transcript.delta"
_TUTOR = "session.output_transcript.delta"

CLOSE_MISSION = (
    "Time is nearly up. Step out of the role play now: in one short, warm sentence "
    "in German at the learner's level, name one thing the learner did well today, "
    "then say goodbye. "
    "Ask nothing more.")
CLOSE_FREE = (
    "Time for today's conversation is nearly up. Close warmly now, in one short "
    "sentence in German at the learner's level, and say goodbye. Ask nothing more.")
# So long before the end he hears that it is near: he can't see the clock, and
# at the end there is no time left to agree on anything.
OFFER_CALL_BEFORE = 90.0
OFFER_CALL_FROM = 240.0  # no shorter call
OFFER_CALL = (
    "About a minute and a half is left. If the conversation is going well and you haven't "
    "agreed on your next call yet, offer it once at the next natural pause.")
ASK_IDLE = (
    "The learner has said nothing for a while. Ask once, kindly, in one short German "
    "question at the learner's level, whether they are still there and would like help. "
    "Then wait quietly.")


class CallGuard:
    def __init__(self, plan: CallPlan, *, clock: Callable[[], float] = time.monotonic,
                 tick: float = 0.25, quiet: float = 1.5, grace: float = 6.0,
                 tail: float = 0.8, offer_call: bool = False) -> None:
        self.plan = plan
        self._offer_call = (offer_call and plan.mode == "free"
                            and (plan.limit_seconds or 0) >= OFFER_CALL_FROM)
        self._clock = clock
        self._tick = tick
        self._quiet = quiet  # his words quiet this long: he has finished
        self._grace = grace  # the longest the end waits for that
        self._tail = tail  # after `call.end`, for his last sounds to reach the app
        self._turns = TranscriptAssembler()
        self._said: list[str] = []
        self.started = clock()
        self._last_learner = self.started
        self._last_tutor: float | None = None
        self._quiet_since = self.started  # the learner's time to think runs from here
        self._asked = False
        self._away = False
        self.nudged = False
        self.ended: str | None = None
        self.sent: list[str] = []  # what it told the tutor, in order (tests, the log)

    # ---- What it sees -------------------------------------------------------

    def observe(self, raw: str) -> None:
        """One upstream event, as raw JSON: only the two transcripts count."""
        if _LEARNER not in raw and _TUTOR not in raw:
            return
        event = parse(raw)
        if event is None:
            return
        delta = event.get("delta")
        if not isinstance(delta, str) or not delta.strip():
            return
        now = self._clock()
        if event.get("type") == _LEARNER:
            self._last_learner = self._quiet_since = now
            self._asked = False
            self._turns.add("learner", delta)
        elif event.get("type") == _TUTOR:
            self._last_tutor = now
            if not self._asked:  # their "Bist du noch da?" gives no new time
                most = self.plan.idle_end
                self._quiet_since = now if most is None else min(now, self._last_learner + most)
            self._turns.add("tutor", delta)

    def away(self) -> None:
        """The learner's phone has lost its connection: nobody to ask."""
        self._away = True

    def back(self, noticed: bool) -> None:
        """It is back, and their time to think begins again; not after a gap
        nobody `noticed`, or a line that breaks now and then would keep a call
        going that the learner has long left."""
        self._away = False
        if noticed:
            self._asked = False
            self._last_learner = self._quiet_since = self._clock()

    def asked_for_help(self) -> None:
        """They tapped for help: they are there, and their time to think begins
        again."""
        self._asked = False
        self._last_learner = self._quiet_since = self._clock()

    @property
    def elapsed(self) -> float:
        return self._clock() - self.started

    def learner_turns(self) -> list[str]:
        """What the learner said so far, turn by turn (a peek: the turn being
        spoken is included and stays open)."""
        done = [t.text for t in self._turns.take_completed() if t.speaker == "learner"]
        self._said += done
        open_turn = self._turns.peek()
        tail = [open_turn.text] if open_turn and open_turn.speaker == "learner" else []
        return [*self._said, *tail]

    def _tutor_talking(self, now: float) -> bool:
        return self._last_tutor is not None and now - self._last_tutor < self._quiet

    # ---- The task -------------------------------------------------------------

    async def run(self, send_event: SendEvent, send_app: SendApp) -> str:
        """Runs until the call must end; returns why ("limit", "allowance",
        "idle"). The relay cancels it when the call ends otherwise."""
        plan = self.plan
        reason: str | None = None
        while reason is None:
            await asyncio.sleep(self._tick)
            now = self._clock()
            t = now - self.started
            if plan.limit_seconds is not None:
                if self._offer_call and t >= plan.limit_seconds - OFFER_CALL_BEFORE:
                    self._offer_call = False
                    self.sent.append(OFFER_CALL)
                    await send_event(thinking(None, OFFER_CALL))
                if not self.nudged and t >= plan.limit_seconds - plan.closing:
                    self.nudged = True
                    await self._tell(send_event,
                                     CLOSE_MISSION if plan.mode == "mission" else CLOSE_FREE)
                if t >= plan.limit_seconds:
                    reason = plan.ends_by or "limit"
                    break
            if self._away:
                continue
            quiet = now - self._quiet_since
            if plan.idle_end is not None and quiet >= plan.idle_end:
                reason = "idle"
                break
            if (plan.idle_ask is not None and not self._asked and quiet >= plan.idle_ask
                    and not self._tutor_talking(now)):
                self._asked = True
                await self._tell(send_event, ASK_IDLE)
        # He finishes the sentence he is in, then the app hears why it ends.
        deadline = self._clock() + self._grace
        while self._tutor_talking(self._clock()) and self._clock() < deadline:
            await asyncio.sleep(self._tick)
        self.ended = reason
        await send_app({"type": "call.end", "reason": reason})
        await asyncio.sleep(self._tail)
        return reason

    async def _tell(self, send_event: SendEvent, text: str) -> None:
        self.sent.append(text)
        await send_event(instructions(None, text))
