"""The relay's third task for a call with limits (the course, phase 3): it
watches the clock and the learner's words, and ends the call calmly.

- **Time:** the tutor can't see a clock, so he is told that the end is near,
  first in a silent note (`wind_down`): with his next turn he answers the
  learner, says that the time is nearly up, and says goodbye. If he hasn't
  said goodbye `closing` seconds before the call's limit, he is told to
  (`close_now`). That is an instruction and can interrupt him, so it waits for
  a pause, but no longer than until half of `closing` is left. After his
  goodbye the call ends once both have been quiet for `after_goodbye` seconds;
  else at the limit, once he has finished the sentence he is in (at most
  `grace` seconds more). The app is told why (`call.end`, a message of ours,
  so it shows a calm ending, never an error) and the call is closed. Its reason
  is the plan's `ends_by`: "limit" (the call's own) or "allowance" (what was
  left of the week).
- **The next call:** before that he is reminded to offer one, and once more if
  he still hasn't (`offer_note`).
- **Both have said goodbye** (app/live/goodbye.py), in a free conversation, once
  he has been told that the end is near or the next call is agreed: it ends
  after `AFTER_BOTH` quiet seconds. One more "Tschüss" doesn't begin them again,
  a sentence or a question does. With time left the reason is "idle": the app
  says then that the conversation is over, not that its time is up.
- **A scene with an end of its own** (`Scene`, app/live/call.py: a rehearsal). Where it has a
  surprise, a silent note lets it come in between: with the learner's `SURPRISE_AT`th turn, or
  once they have said all they came to say (left to him, he put it into his own question or
  said it three times). When all is said, the next note lets him bring it to its natural end.
  When they have said goodbye in it and he has answered as the person he plays, or only he has
  and nothing comes back, he is told to step out of his role. A goodbye in the scene ends no
  call: only his own after that does, after `AFTER_BOTH` quiet seconds (`after_goodbye`, if he
  says none or the learner still asks something). The reason is "idle" there, too.
- **Idle:** the learner's time to think begins with their own last word or
  the tutor's, whichever is later: an explanation never uses it up. After
  `idle_ask` seconds of it the tutor asks once whether they are still there;
  after `idle_end` seconds the call ends with "idle". That question doesn't
  begin the time again, and nor does a tutor who goes on talking to nobody
  for longer than `idle_end`. Words from the learner do, and then the
  question may come again. A beginner is helped along before that: `idle_help`
  seconds after his voice was over (his words end earlier) he makes his
  question easier (`MAKE_EASIER`), once in each silence, and that gives no new
  time either. It never comes while the learner is heard, with their microphone
  off, or while he is having something looked up. While the learner's phone has lost its connection
  (app/live/line.py) nobody is asked, and after a gap they noticed it begins
  again. Nor is anybody asked once he has been told to come to the end.
- **The beginning:** he opens every call, usually within a second. Now and then nothing
  comes until something is said to him, so after `BEGIN_WITHIN` seconds he is told to
  begin (`BEGIN`), twice at most. That silence isn't the learner's.
- **After a tap** he is told to stop and listen (app/live/relay.py). Once he then
  waited to be called by his name, so when the learner has said something and
  nothing of his has come for `ANSWER_WITHIN` seconds, he is reminded to answer
  (`ANSWER_THEM`), once for each tap.
- **Without one** the learner may only be looking for the next word. So he is reminded after
  `STILL_QUIET` seconds, and only where their sentence can be over (`may_go_on`), once for
  each of their turns.

A silent note cancels what he is just having looked up, so all of them wait for
the answer to that.

It also keeps the learner's turns, for the mission's result
(app/live/mission.py). A call without limits has no guard: the relay runs
as it did before the course."""

import asyncio
import time
from collections.abc import Awaitable, Callable

from app.brain.base import instructions, parse, thinking
from app.brain.next_call import offers_a_call
from app.live.call import Scene
from app.live.goodbye import GOODBYE, Parting
from app.live.sound import VOICE_DB, Microphone, loudness, pcm_of
from app.notebook.clean import joined
from app.notebook.sentences import may_go_on
from app.sessions.allowance import CallPlan
from app.sessions.transcript import TranscriptAssembler, Turn
from app.watch.reports import report

SendEvent = Callable[[dict], Awaitable[str | None]]
SendApp = Callable[[dict], Awaitable[None]]

_LEARNER = "session.input_transcript.delta"
_TUTOR = "session.output_transcript.delta"
_HIS_VOICE = '"session.output_audio.delta"'
_READY = '"session.started"'
_LOOKING_UP = '"session.delegation.created"'
_LOOKED_UP = '"session.commentary.appended"'
LOOKUP_MOST = 6.0  # it is over by then, whatever happens (DeskTiming, app/brain/desk.py)

# So long before the end he hears that it is near, in calls long enough for it.
WIND_DOWN_BEFORE = 35.0
WIND_DOWN_FROM = 120.0
# And so long before it that he may offer the next call; at the end there is no time
# left to agree on anything.
OFFER_CALL_BEFORE = (120.0, 70.0)
OFFER_CALL_FROM = 240.0  # no shorter call

# Asked why he had said goodbye, he once made up a reason of his own.
_THE_TIME_ENDS_IT = (
    " If they go on after your goodbye, answer in one short sentence and tell them kindly "
    "again that the time is up: the time ends this conversation, neither they nor you.")
_BACK_ON_MONDAY = (
    " Their free minutes for this week are used up then; new ones come on Monday.")


def _talked(seconds: float) -> str:
    """For a learner who asks: he can't see it himself."""
    minutes = max(1, round(seconds / 60))
    return (f"The two of you have talked for about {minutes} minute"
            f"{'' if minutes == 1 else 's'} in this call. ")


def wind_down(plan: CallPlan, seconds: float, calls: bool = False) -> str:
    """The silent note shortly before the end. `seconds`: how long they have talked;
    `calls`: they may be agreeing on the next one."""
    text = "About half a minute is left. " + _talked(seconds)
    text += "Come to the end with your next turn. "
    text += ("First answer the learner's last line in your role, in one short sentence. Then "
             "step out of the role: tell them " if plan.mode == "mission" else
             "First answer what the learner has just said or asked. Then tell them ")
    text += ("in German, at their level, that your time together is nearly up, name one "
             "thing they did well, and say goodbye. Ask nothing new.")
    if calls:
        text += (" If the two of you are just agreeing on your next call, finish that first, "
                 "with the backend.")
    if plan.ends_by == "allowance":
        text += _BACK_ON_MONDAY
    return text + _THE_TIME_ENDS_IT


def close_now(plan: CallPlan) -> str:
    """What he is told if he hasn't said goodbye by then."""
    text = "The time is up in a few seconds, and you haven't said goodbye yet. "
    if plan.mode == "mission":
        text += ("Answer the learner's last line in a few words, then step out of the role play: "
                 "in one short, warm sentence in German, at their level, tell them that your "
                 "time together is up and name one thing they did well, then say goodbye. ")
    else:
        text += ("If the learner has just said or asked something, answer that first, in a few "
                 "words. Then tell them in German, at their level, that your time together is "
                 "up, and say goodbye warmly. ")
    text += "Ask nothing more."
    if plan.ends_by == "allowance":
        text += _BACK_ON_MONDAY
    return text + _THE_TIME_ENDS_IT


def offer_note(plan: CallPlan, seconds: float) -> str:
    """The silent reminder to offer the next call, after `seconds` of this one. With the
    week's minutes used up by it, Monday comes first: at the end of the note it wasn't
    followed, and they agreed on "tomorrow" (2026-12-25)."""
    left = (plan.limit_seconds or 0) - seconds
    text = f"About {'two minutes are' if left > 90 else 'a minute is'} left. {_talked(seconds)}"
    offer = ("If you haven't offered your next call yet, do it with your next turn: answer the "
             "learner first, then offer to call them again")
    if plan.ends_by == "allowance":
        text += ("Their free minutes for this week are used up with this call; new ones come on "
                 f"Monday. {offer} on Monday or later, and ask only for the time (\"Ab Montag "
                 "gibt es wieder Minuten. Soll ich am Montag um fünf anrufen?\"). Never ask "
                 "openly which day.")
    else:
        text += f"{offer}, and ask which day and time suits them."
    return text + (" If they don't want to, leave it. Then go on talking: you will be told when "
                   "the time is up.")


# From the start of his session to his first word: 0.6 s as a rule and never more than 1.6 in
# 25 calls, but 14 in two others, until a note for the learner's silence came (2026-12-29).
BEGIN_WITHIN = 3.0
BEGIN = ("You haven't said anything yet, and the learner is waiting for you. Speak now, and begin "
         "exactly as you were asked to.")

MAKE_EASIER = (
    "The learner is looking for words. Make it easier in one short sentence at their level: "
    "say your question again more simply, with two answers to choose from. Don't ask whether "
    "they are still there, and don't answer for them.")
AFTER_A_SOUND = 2.0  # of theirs it waits: the words to it may still be on their way
WORDS_COME = 4.0  # after a voice of theirs; without any by then it was a cough

ASK_IDLE = (
    "The learner has said nothing for a while. Ask once, kindly, in one short German "
    "question at the learner's level, whether they are still there and would like help. "
    "Then wait quietly.")

AFTER_BOTH = 4.0  # quiet seconds, when both have said goodbye
_HIS_VOICE_AFTER = 6.0  # goes on for so long at most, once his words are there
# In a scene, the longest wait for an answer to a goodbye: his to theirs, theirs to his; and
# for one to what he still asks them after theirs.
HE_ANSWERS, THEY_ANSWER, THEY_THINK = 2.5, 5.0, 8.0
# What they want, their name, and an answer or two: then the scene is well under way.
SURPRISE_AT = 4

ANSWER_WITHIN = 6.0
ANSWER_THEM = (
    "The learner has finished and is waiting for you: answer what they have just said.")
# In the recorded calls every answer but one in 300 began within 5 s of their last word, and no
# learner was quiet for so long in the middle of a sentence. (Left to him, "if they broke off,
# say nothing", he spoke into both sentences that broke off, 2026-12-30.)
STILL_QUIET = 8.0


class CallGuard:
    def __init__(self, plan: CallPlan, *, clock: Callable[[], float] = time.monotonic,
                 tick: float = 0.25, quiet: float = 3.0, grace: float = 6.0,
                 tail: float = 0.8, after_goodbye: float = 10.0,
                 offer_call: bool = False, scene: Scene | None = None) -> None:
        self.plan = plan
        self._scene = scene
        self._surprised_at = 0  # in which of their turns he was told of the surprise
        self._settling = False  # he has been told that all is said
        self._looked_at = 0.0  # up to which word of theirs that was looked for
        self._out_since: float | None = None  # when he was told to step out of the scene
        limit = plan.limit_seconds or 0
        self._offer_call = offer_call and plan.mode == "free" and limit >= OFFER_CALL_FROM
        self._offers = list(OFFER_CALL_BEFORE) if self._offer_call else []  # still to come
        self._wind_down = limit >= WIND_DOWN_FROM  # still to come
        self._close = plan.closing > 0  # still to come
        self._clock = clock
        self._tick = tick
        # His words quiet this long: he has finished. They come ahead of his voice, which
        # goes on for 1.7 s after the last of them, or 2.9 s (one turn in ten is longer
        # still; measured over 211 turns, 2026-12-25).
        self._quiet = quiet
        self._grace = grace  # the longest the end waits for that
        self._tail = tail  # after `call.end`, for his last sounds to reach the app
        self._after_goodbye = after_goodbye
        self._turns = TranscriptAssembler()
        self._said: list[Turn] = []  # both, as far as their turns are over
        self.started = clock()
        self._last_learner = self.started
        self._last_tutor: float | None = None
        self._ready: float | None = None  # since then he could begin, and hasn't
        self._begins = 2  # how often he may be told to
        self._quiet_since = self.started  # the learner's time to think runs from here
        self._asked = False
        self._helped = False  # in this silence, by an easier question
        self._voice_until: float | None = None  # when his voice was heard last
        self._microphone = Microphone()
        self._heard_them = self.started - AFTER_A_SOUND  # when the learner was, last
        self._voice_began = self.started  # that voice of theirs
        self._microphone_at = self.started  # when the last piece of its sound came
        self._muted = False
        self._unmuted_at = self.started
        self._away = False
        self._lookup_since: float | None = None
        self._stopped = False  # by a tap, and he hasn't answered what they said since
        self._unanswered: float | None = None  # when their last word came, till he speaks
        self._last_words = ""  # his, since the end is near
        self._goodbye = False  # he has said it
        self._parting = Parting(scene=scene is not None)
        self._agreed = False  # on the next call
        self._told = False  # that he is to come to the end
        self.ended: str | None = None
        self.sent: list[str] = []  # what it told the tutor, in order (tests, the log)

    # ---- What it sees -------------------------------------------------------

    def observe(self, raw: str) -> None:
        """One upstream event, as raw JSON: the two transcripts count, and whether
        something is being looked up for him."""
        if _READY in raw:
            self._ready = self._clock()
            return
        if _LOOKING_UP in raw or _LOOKED_UP in raw:
            now = self._clock()
            self._lookup_since = now if _LOOKING_UP in raw else None
            if self._unanswered is not None:  # an answer that has come is spoken next
                self._unanswered = now
        his_voice = _HIS_VOICE in raw
        if _LEARNER not in raw and _TUTOR not in raw and not his_voice:
            return
        event = parse(raw)
        if event is None:
            return
        if his_voice:
            if loudness(pcm_of(event.get("delta"))) > VOICE_DB:
                self._voice_until = self._clock()
            return
        delta = event.get("delta")
        if not isinstance(delta, str) or not delta.strip():
            return
        now = self._clock()
        self._ready = None
        if event.get("type") == _LEARNER:
            self._they_are_there(now)
            self._unanswered = now
            self._turns.add("learner", delta, *self._at(now))
            self._parting.add("learner", delta, now)
        elif event.get("type") == _TUTOR:
            self._last_tutor = now
            if self._unanswered is not None:  # (what was on its way at the tap comes sooner)
                self._answered()
            if not self._asked and not self._helped:  # (what he asks then gives no new time)
                most = self.plan.idle_end
                self._quiet_since = now if most is None else min(now, self._last_learner + most)
            self._turns.add("tutor", delta, *self._at(now))
            self._parting.add("tutor", delta, now)
            self._hear_him(now, delta)

    def _they_are_there(self, now: float) -> None:
        """Their time to think begins again."""
        self._last_learner = self._quiet_since = now
        self._asked = self._helped = False

    def hear_them(self, pcm: bytes) -> None:
        """A piece of their microphone's sound, whose words come later."""
        self._microphone_at = self._clock()
        if self._microphone.add(pcm):
            if self._microphone_at - self._heard_them > AFTER_A_SOUND:
                self._voice_began = self._microphone_at
            self._heard_them = self._microphone_at

    def muted(self, off: bool) -> None:
        """They have turned their microphone off, or on again: then they are about to speak."""
        self._muted = off
        if not off:
            self._unmuted_at = self._clock()

    @property
    def their_turn(self) -> bool:
        """He has said something, and nothing of theirs has come since: no words, and no
        voice whose words may still be on their way (`WORDS_COME`)."""
        turn = self._turns.peek()
        begun = (self._heard_them > (self._voice_until or self._last_tutor or 0.0)
                 and self._microphone_at - self._heard_them < WORDS_COME)
        return turn is not None and turn.speaker == "tutor" and not begun

    def _hear_him(self, now: float, delta: str) -> None:
        """Whether he has done by himself what a note would ask him for."""
        turn = self._turns.peek()
        if self._offers and turn is not None and offers_a_call(turn.text):
            self._offers.clear()
        limit = self.plan.limit_seconds
        if limit is not None and now - self.started >= limit - WIND_DOWN_BEFORE:
            self._last_words += delta
            self._goodbye = self._goodbye or GOODBYE.search(self._last_words) is not None

    def next_call(self, agreed: bool) -> None:
        """The two have set their next call, or taken it back."""
        self._agreed = agreed

    @property
    def _both_said_goodbye(self) -> bool:
        """... and nothing keeps them. (Before the end is near "Bis morgen!" may only
        confirm the day: there the learner's has to be a "Tschüss".)"""
        return (self.plan.mode == "free" and self._parting.since is not None
                and (self._told or self._agreed and self._parting.firm))

    @property
    def _his_voice_ends(self) -> float:
        """His last word, or his voice, which goes on a little after it."""
        words = self._last_tutor or 0.0
        return max(words, min(self._voice_until or 0.0, words + _HIS_VOICE_AFTER))

    def _all_said(self) -> bool:
        """Looked for only when there is a new word of theirs."""
        if self._looked_at >= self._last_learner:
            return False
        self._looked_at = self._last_learner
        return self._scene.all_said(self.learner_turns())

    def _may_be_speaking(self, now: float) -> bool:
        """The learner is heard, or was just now, and the words to it may still come. (A
        noise that goes on without any isn't theirs.)"""
        return (now - self._heard_them < AFTER_A_SOUND
                and now - max(self._voice_began, self._last_learner) < WORDS_COME)

    def _goodbyes(self) -> tuple[bool, bool]:
        """Who has said goodbye in the scene: they, he. ("Bis Montag!" of theirs can also be
        the day they have just agreed on, as long as not all is said.)"""
        he = self._parting.said_by("tutor")
        they = self._parting.said_by("learner")
        return they and (self._parting.firm or self._settling or he), he

    @property
    def _scene_closes(self) -> bool:
        """It comes to its end by itself: he needs no note about the time."""
        return self._scene is not None and (self._out_since is not None or any(self._goodbyes()))

    def _leaves_the_scene(self, now: float) -> bool:
        """Somebody has said goodbye in it, and nothing more comes."""
        they, he = self._goodbyes()
        if not (they or he) or self._may_be_speaking(now):
            return False
        turn = self._turns.peek()
        if they and turn is not None and turn.speaker == "learner":
            return now - self._last_learner >= HE_ANSWERS
        if they and he:
            return self._pause(now)
        return (now - max(self._his_voice_ends, self._last_learner)
                >= (THEY_ANSWER if he else THEY_THINK))

    def _scene_has_ended(self, now: float) -> bool:
        """He has stepped out of it and said goodbye, and nothing keeps them."""
        if self._out_since is None or self._may_be_speaking(now):
            return False
        done = self._parting.said_by("tutor") and not self._parting.asked
        return (now - max(self._out_since, self._his_voice_ends, self._last_learner)
                >= (AFTER_BOTH if done else self._after_goodbye))

    def _parted(self, now: float) -> bool:
        if not self._both_said_goodbye:
            return False
        since = self._parting.since
        his_voice = min(self._voice_until or 0.0, since + _HIS_VOICE_AFTER)
        return (now - max(since, his_voice) >= AFTER_BOTH
                and now - max(self._heard_them, self._parting.open_at) >= AFTER_A_SOUND)

    def tapped(self) -> None:
        """They have stopped him: they are there, and what they say next needs an
        answer."""
        self.asked_for_help()
        self._stopped = True

    def _answered(self) -> None:
        self._stopped, self._unanswered = False, None

    def away(self) -> None:
        """The learner's phone has lost its connection: nobody to ask."""
        self._away = True

    def back(self, noticed: bool) -> None:
        """It is back, and their time to think begins again; not after a gap
        nobody `noticed`, or a line that breaks now and then would keep a call
        going that the learner has long left."""
        self._away = False
        if noticed:
            self._answered()  # (he is told to speak now)
            self._they_are_there(self._clock())

    def asked_for_help(self) -> None:
        """They tapped for help: they are there, and their time to think begins
        again."""
        self._unanswered = None
        self._they_are_there(self._clock())

    @property
    def elapsed(self) -> float:
        return self._clock() - self.started

    def learner_turns(self) -> list[str]:
        """What the learner said so far, turn by turn (a peek: the turn being
        spoken is included and stays open). In a scene that is over once their
        sentences are said, one that the transcript cut in two is one turn again:
        "Wie hoch sind die", his first word "Die", "Nebenkosten" (one turn in twenty)."""
        self._said += self._turns.take_completed()
        open_turn = self._turns.peek()
        turns = [*self._said, *([open_turn] if open_turn else [])]
        return [t.text for t in (turns if self._scene is None else joined(turns))
                if t.speaker == "learner"]

    def _at(self, now: float) -> tuple[int, int]:
        """When a word came, in milliseconds of the call."""
        at = round((now - self.started) * 1000)
        return at, at

    def _tutor_talking(self, now: float) -> bool:
        return self._last_tutor is not None and now - self._last_tutor < self._quiet

    def _pause(self, now: float) -> bool:
        """He has finished, and the learner hasn't begun: an instruction interrupts
        neither of them. (After the learner's words it is his turn: he is about to
        answer, or they are looking for the next one.)"""
        turn = self._turns.peek()
        return (not self._away and not self._tutor_talking(now)
                and (turn is None or turn.speaker == "tutor"))

    def _looking_up(self, now: float) -> bool:
        return self._lookup_since is not None and now - self._lookup_since < LOOKUP_MOST

    def _owes(self, now: float) -> bool:
        """Their words have had no answer for too long."""
        if self._unanswered is None or self._told or self._looking_up(now):
            return False
        if self._stopped:
            return now - self._unanswered >= ANSWER_WITHIN
        turn = self._turns.peek()
        return (now - max(self._unanswered, self._heard_them) >= STILL_QUIET
                and not self._parting.said_by("tutor")
                and turn is not None and not may_go_on(turn.text))

    def _needs_help(self, now: float) -> bool:
        """The learner has looked for words for so long that an easier question helps."""
        after = self.plan.idle_help
        if (after is None or self._last_tutor is None  # he hasn't asked them anything yet
                or self._helped or self._asked or self._told or self._muted
                or self._looking_up(now) or self._tutor_talking(now)
                or self._parting.said_by("tutor") or self._parting.said_by("learner")):
            return False
        over = self._voice_until
        if self._last_tutor is not None and (over is None or over < self._last_tutor):
            over = self._last_tutor + self._quiet  # his words are all that has come
        return (now - max(self._quiet_since, self._unmuted_at, over or 0.0) >= after
                and now - self._heard_them >= AFTER_A_SOUND)

    # ---- The task -------------------------------------------------------------

    async def run(self, send_event: SendEvent, send_app: SendApp) -> str:
        """Runs until the call must end; returns why ("limit", "allowance",
        "idle"). The relay cancels it when the call ends otherwise."""
        plan = self.plan
        reason: str | None = None
        while reason is None:
            await asyncio.sleep(self._tick)
            now = self._clock()
            if plan.limit_seconds is not None:
                left = plan.limit_seconds - (now - self.started)
                if left <= 0:
                    reason = plan.ends_by or "limit"
                    break
                await self._near_the_end(send_event, now, left)
            if self._away:
                continue
            if self._scene is not None:
                await self._follow_the_scene(send_event, now)
                if self._scene_has_ended(now):
                    report("parted")
                    reason = "idle"
                    break
            if self._parted(now):
                report("parted")
                reason = plan.ends_by or "limit" if self._told else "idle"
                break
            if self._goodbye and now - max(self._last_learner, self._last_tutor or 0.0) >= (
                    self._after_goodbye):
                reason = plan.ends_by or "limit"
                break
            if (self._ready is not None and self._begins and now - self._ready >= BEGIN_WITHIN
                    and now - self._heard_them >= AFTER_A_SOUND):
                self._begins, self._ready = self._begins - 1, now
                await self._tell(send_event, BEGIN)
            if self._owes(now):
                self._answered()
                await self._tell(send_event, ANSWER_THEM)
            quiet = now - self._quiet_since
            if plan.idle_end is not None and quiet >= plan.idle_end:
                reason = "idle"
                break
            if self._needs_help(now):
                self._helped = True
                own = self._scene.easier if self._scene else None
                await self._tell(send_event, own or MAKE_EASIER)
            if (plan.idle_ask is not None and not self._asked and not self._told
                    and quiet >= plan.idle_ask and not self._tutor_talking(now)):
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

    async def _near_the_end(self, send_event: SendEvent, now: float, left: float) -> None:
        """Tells him what is due with `left` seconds to go, each thing once."""
        closing = self.plan.closing
        last_chance = left <= closing / 2
        if ((self._looking_up(now) or self._scene_closes) and not last_chance
                or self._both_said_goodbye):
            return
        if self._offers and left <= self._offers[0]:
            self._offers.pop(0)
            await self._note(send_event, offer_note(self.plan, now - self.started))
        if self._wind_down and left <= WIND_DOWN_BEFORE:
            self._wind_down, self._told = False, True
            await self._note(send_event, wind_down(self.plan, now - self.started,
                                                   self._offer_call))
        if (self._close and left <= closing and not self._goodbye
                and (last_chance or self._pause(now))):
            self._close, self._told = False, True
            await self._tell(send_event, close_now(self.plan))

    async def _follow_the_scene(self, send_event: SendEvent, now: float) -> None:
        """Tells him of its surprise and when it comes to its end, each thing once; not once he
        knows that the time is up: that takes him out of his role, too."""
        if self._told or self._looking_up(now):
            return
        turns, said = len(self.learner_turns()), not self._settling and self._all_said()
        if (self._scene.surprise and not self._surprised_at and not any(self._goodbyes())
                and (said or turns >= SURPRISE_AT)):
            self._surprised_at = turns
            await self._note(send_event, self._scene.surprise)
        elif said and turns > self._surprised_at:  # (one thing for each of his turns)
            self._settling = True
            await self._note(send_event, self._scene.settle)
        if self._leaves_the_scene(now):
            self._scene.over = self._told = True
            self._out_since = now
            self._parting = Parting()  # what the two said in the scene is no goodbye
            await self._tell(send_event, self._scene.step_out)

    async def _note(self, send_event: SendEvent, text: str) -> None:
        """Silently: it shapes his next turn and asks for nothing now."""
        self.sent.append(text)
        await send_event(thinking(None, text))

    async def _tell(self, send_event: SendEvent, text: str) -> None:
        self.sent.append(text)
        await send_event(instructions(None, text))
