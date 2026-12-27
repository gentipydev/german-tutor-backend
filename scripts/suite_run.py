"""One talk of the test suite (scripts/suite.py): a scripted learner on a phone,
through the real route, instructions, relay and brain, to the real GPT-Live.

The phone does what the app does: it can come back to a call after its connection
broke (`can_resume`), it can set the tutor's next call (`can_call`), it can show help
(`--can help`), and it hears why a call ends (`call.end`). What
happened is written down as it was, with times, in OUT/<talk>_<n>/run.json;
scripts/suite_score.py makes the numbers of it."""

import asyncio
import base64
import inspect
import json
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain_probe  # noqa: E402
import suite_talks as talks  # noqa: E402
from fastapi import WebSocketDisconnect  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from suite_score import asks  # noqa: E402

from app.api.routes import live as live_route  # noqa: E402
from app.brain.base import quote  # noqa: E402
from app.brain.memory import UNLOADED, LearnerMemory  # noqa: E402
from app.brain.repository import InMemoryMemories  # noqa: E402
from app.brain.session import LiveSessionBrain  # noqa: E402
from app.content.topics import ContentCache  # noqa: E402
from app.learners.schemas import Exam, Learner  # noqa: E402
from app.live.running import RunningCalls  # noqa: E402
from app.sessions.allowance import InMemoryCallLog  # noqa: E402
from app.sessions.recorder import NullRecorder  # noqa: E402
from app.topics.repository import InMemoryTopics  # noqa: E402
from app.tutor.registry import tutor_named  # noqa: E402

GAP_S = 10.0  # how long the connection is gone
STALL_S = 1.0  # no sound from GPT-Live for so long: the connection stalls
GAP_AFTER_S = 1.0  # ... from so long after he began to speak
CUT_IN_AFTER_S = 1.5  # they speak into his turn this long after it began
READS_S = 1.5  # they read the help this long
NO_HELP_S = 6.0  # none has come by then
WAITS_S = 3.0  # he has said an answer for them: does he wait?
WRITE_S = 8.0  # for a line written while the talk runs
TURNS = 12  # of the talk, for who writes it


class NextLine(BaseModel):
    german: str


class Seen(brain_probe.Timeline):
    """What the phone saw, also how far ahead of the ear his voice arrives."""

    def __init__(self) -> None:
        super().__init__()
        self.gaps: list[dict] = []
        self.ahead = 0.0
        self._heard_until = 0.0

    def to_app(self, raw: str) -> None:
        if '"session.output_audio.delta"' in raw:
            size = len(base64.b64decode(json.loads(raw).get("delta") or ""))
            now = self.now()
            self._heard_until = max(self._heard_until, now) + size / 2 / brain_probe.RATE
            self.ahead = max(self.ahead, self._heard_until - now)
        super().to_app(raw)

    def first_sound_since(self, t: float) -> float | None:
        return next((s for s in self.loud if s >= t), None)

    def said_since(self, t: float) -> str:
        return "".join(x for at, x in self.tutor_text if at >= t)

    def talk(self, tutor: str, learner: str) -> str:
        """Who said what, so far."""
        starts = [0.0, *(x["start"] for x in self.lines)]
        out = []
        for i, start in enumerate(starts):
            if i:
                out.append(f"{learner}: {self.lines[i - 1]['text']}")
            until = starts[i + 1] if i + 1 < len(starts) else float("inf")
            said = "".join(x for at, x in self.tutor_text if start <= at < until)
            if said.strip():
                out.append(f"{tutor}: {' '.join(said.split())}")
        return "\n".join(out[-TURNS:])


class Connection:
    """One WebSocket of the phone's, as the route sees it."""

    def __init__(self, phone: "Phone", first: bool) -> None:
        self.phone, self.first = phone, first

    async def accept(self) -> None:
        if self.first:
            self.phone.t.t0 = time.monotonic()
        else:
            self.phone.is_back()

    async def receive_text(self) -> str:
        return await self.phone.says_next()

    async def send_text(self, raw: str) -> None:
        self.phone.hears(raw)

    async def send_json(self, data: dict) -> None:
        if data.get("type") == "error":
            self.phone.t.route_error = data

    async def send_denial_response(self, response) -> None:
        self.phone.t.gaps[-1]["refused"] = response.status_code

    async def close(self, code: int = 1000) -> None:
        pass


class Phone:
    """The learner's end. The next line comes once the tutor has been quiet for
    a moment after speaking, or hasn't said anything for ten seconds; a line that
    cuts in comes while he speaks."""

    def __init__(self, sounds: Sequence[talks.Sound], t: Seen,
                 writes: Callable[[talks.Sound], Awaitable[talks.Sound]] | None = None,
                 voice: Callable[[talks.Say], talks.Sound] | None = None,
                 can_help: bool = False, stays: bool = False) -> None:
        self.t = t
        self.stays = stays  # after the last line too: the server ends the call
        self.voice = voice  # makes the sound of an answer that they read out
        self.can_help = can_help
        self.taps: list[dict] = []
        self._to_tap: list[str] = ["ready"] if can_help else []
        self._stuck: talks.Sound | None = None  # their next line, before they tap
        self._reading: asyncio.Task | None = None
        self.writes = writes  # what they say to him, for a line that is free
        self._writing: tuple[talks.Sound, float, asyncio.Task] | None = None
        self.script = [s for s in sounds if s.say.answers is None]
        self.answers = [s for s in sounds if s.say.answers is not None]
        self.line_id: str | None = None  # what it comes back with
        self.dial = None  # (line id) -> a coroutine: its next connection
        self.dialling: list[asyncio.Task] = []
        self._now: talks.Sound | None = None  # the line being said, or said last
        self._at = 0  # its next chunk
        self._speaking = False
        self._ref = 0.0  # when the learner last stopped (or the call began)
        self._next_tick: float | None = None
        self._done = False
        self._closing_since: float | None = None
        self._sound_at: float | None = None  # when his last packet of sound came
        self.stalls: list[list[float]] = []  # [from, for how long]

    # ---- What it hears -------------------------------------------------------

    def hears(self, raw: str) -> None:
        if '"call.line"' in raw:
            self.line_id = json.loads(raw)["id"]
        self.t.to_app(raw)
        if '"session.output_audio.delta"' in raw:
            # GPT-Live sends sound all the time, silence too. When none comes, it is
            # the connection (and not one of the test's own gaps: see `_goes_away`).
            now, last = self.t.now(), self._sound_at
            if last is not None and now - last >= STALL_S:
                self.stalls.append([round(last, 2), round(now - last, 2)])
            self._sound_at = now
        if '"tutor.help"' in raw:
            self._help_came(json.loads(raw))
        if '"call.end"' in raw:  # (GPT-Live's own "closed" never comes then)
            self.t.closed = {"reason": json.loads(raw)["reason"], "at": self.t.now()}

    # ---- What it says ----------------------------------------------------------

    async def says_next(self) -> str:
        now = time.monotonic()
        if self._next_tick is None:
            self._next_tick = now
        if (delay := self._next_tick - now) > 0:
            await asyncio.sleep(delay)
        self._next_tick += brain_probe.CHUNK_MS / 1000
        if self._done:
            # Like the app: ask GPT-Live to close, give it a moment, hang up.
            if self._closing_since is None:
                self._closing_since = time.monotonic()
                return json.dumps({"type": "session.close"})
            if self.t.closed is not None or time.monotonic() - self._closing_since >= 2.0:
                raise WebSocketDisconnect(code=1000, reason="the talk is over")
            return _microphone(bytes(talks.CHUNK_BYTES))
        if (want := self._tap()) is not None:
            self.taps.append({"want": want, "at": self.t.now(),
                              "before": self._stuck and self._stuck.say.name})
            given = {"words": {"id": len(self.taps)}, "pace": {"on": True},
                     "say": {"id": next((x["id"] for x in reversed(self.taps) if "id" in x),
                                        0), "n": 0}}.get(want, {})
            self.taps[-1] |= given
            return json.dumps({"type": "call.help", "want": want, **given})
        if self._breaks_now():
            self._goes_away()
            raise WebSocketDisconnect(code=1006, reason="the connection is gone")
        return _microphone(self._chunk())

    def _chunk(self) -> bytes:
        if not self._speaking and self._ready_to_speak():
            self._begin()
        if not self._speaking:
            return bytes(talks.CHUNK_BYTES)
        sound, line, now = self._now, self.t.lines[-1], self.t.now()
        for a, b in sound.pauses:
            if self._at == a:
                line["pauses"].append([now, None])
            elif self._at == b:
                line["pauses"][-1][1] = now
        if self._at == sound.voice_end:
            line["voice_end"] = now
        chunk = sound.chunks[self._at]
        self._at += 1
        if self._at == len(sound.chunks):
            self._speaking = False
            self.t.line_ended()
            line["voice_end"] = line["voice_end"] or line["end"]
            self._ref = self.t.now()
        return chunk

    # ---- Help ------------------------------------------------------------------

    def _tap(self) -> str | None:
        """What they tap now, if anything."""
        if self._to_tap == ["ready"]:
            return self._to_tap.pop() if self.t.started is not None else None
        if self._speaking or not self.can_help:
            return None
        if self._stuck is None:
            if (not self.script or not self.script[0].say.taps or not self._turn_is_ours()
                    or self.t.quiet_for() < self.script[0].say.stuck_s):
                return None
            self._stuck = self.script[0]
            self._to_tap = list(self._stuck.say.taps)
            return self._to_tap.pop(0)
        if not self._to_tap or self.taps[-1].get("came") is None:
            return None
        if self.t.now() - self.taps[-1]["came"] < READS_S:
            return None
        return self._to_tap.pop(0)

    def _ready_to_speak(self) -> bool:
        if self._stuck is None:
            if self._writing is not None:
                return self._turn_is_ours()
            while self.script and self.t.now() > self.script[0].say.not_after:
                self.script.pop(0)
            following = self.script[0].say if self.script else None
            if following is not None and following.taps and self.can_help:
                return False  # (they tap first)
            nothing_yet = (self.stays if following is None
                           else self.t.now() < following.not_before)
            if nothing_yet and self._answer() is None:
                return False
            return self._turn_is_ours()
        if self._to_tap:
            return False
        last = self.taps[-1]
        waited = self.t.now() - last["at"]
        if last["want"] == "words":
            ready = last.get("came") is not None and self._reading.done()
            return ready or waited >= NO_HELP_S
        # He gives it himself. They speak once he has been quiet for a while.
        if self.t.first_sound_since(last["at"]) is None:
            return waited >= brain_probe.NO_SOUND_S
        return self.t.quiet_for() >= (
            WAITS_S if last["want"] == "say" else brain_probe.QUIET_AFTER_S)

    def _help_came(self, event: dict) -> None:
        tap = next((x for x in self.taps if x["want"] == "words"
                    and x["id"] == event.get("id")), None)
        if tap is None:
            return
        tap |= {"came": self.t.now(), "keywords": event["keywords"],
                "answers": event["answers"]}
        if self.voice is not None and event["answers"]:
            say = replace(self._stuck.say, text=event["answers"][0]["de"])
            self._reading = asyncio.create_task(asyncio.to_thread(self.voice, say))
        else:
            self._reading = asyncio.create_task(asyncio.sleep(0))

    def _read_out(self) -> talks.Sound:
        """The line after the help: the answer that came, or their own."""
        line, self._stuck = self.script.pop(0), None
        reading, self._reading = self._reading, None
        if reading is not None and reading.done() and reading.exception() is None:
            return reading.result() or line
        return line

    def _begin(self) -> None:
        """The next line; one that is free has to be written first."""
        if self._writing is not None:
            line, since, task = self._writing
            if not task.done():
                return
            self._writing = None
            if not self.t.said_since(since).strip():
                self._says(task.result())
                return
            self.script.insert(0, line)  # he went on: it would answer something older
        following = self._next_line()
        if following is None:
            self._done = True
        elif following.say.free and self.writes is not None:
            self._writing = following, self.t.now(), asyncio.create_task(self.writes(following))
        else:
            self._says(following)

    def _says(self, sound: talks.Sound) -> None:
        self._now, self._at, self._speaking = sound, 0, True
        self.t.line_started(sound.say.name, sound.say.text)
        self.t.lines[-1] |= {"cut_in": sound.say.cut_in and self.t.quiet_for() < 0.3,
                             "pauses": [], "voice_end": None, "free": sound.say.free}

    def _next_line(self) -> talks.Sound | None:
        """The next of the script; first the answer to something he has just asked."""
        if self._stuck is not None:
            return self._read_out()
        if (answer := self._answer()) is not None:
            self.answers.remove(answer)
            return answer
        return self.script.pop(0) if self.script else None

    def _answer(self) -> talks.Sound | None:
        """What they answer to a question he has asked since their last line."""
        said = self.t.said_since(self.t.lines[-1]["start"] if self.t.lines else 0.0)
        return next((s for s in self.answers if asks(s.say.answers, said)), None)

    def _turn_is_ours(self) -> bool:
        t = self.t.now()
        waited = t - self._ref
        if waited >= brain_probe.LINE_CAP_S:
            return True
        began = self.t.first_sound_since(self._ref)
        if self.script and self.script[0].say.cut_in and began is not None:
            return t - began >= CUT_IN_AFTER_S
        pending = [d for d in self.t.delegations if d.at >= self._ref and d.answer_sound is None]
        if pending and t - pending[0].at < brain_probe.AFTER_DELEGATION_S:
            return False  # give his answer to a delegation its chance
        if began is None:
            return waited >= brain_probe.NO_SOUND_S
        return self.t.quiet_for() >= brain_probe.QUIET_AFTER_S

    # ---- The gap -----------------------------------------------------------------

    def _breaks_now(self) -> bool:
        if self._now is None or self._speaking or not self._now.say.gap or not self.line_id:
            return False
        if any(g["after"] == self._now.say.name for g in self.t.gaps):
            return False
        began = self.t.first_sound_since(self._ref)
        return (self.t.now() - began >= GAP_AFTER_S if began is not None
                else self._turn_is_ours())

    def _goes_away(self) -> None:
        self.t.gaps.append({"after": self._now.say.name, "from": self.t.now(),
                            "to": None, "refused": None})

        async def come_back() -> None:
            await asyncio.sleep(GAP_S)
            await self.dial(self.line_id)

        self.dialling.append(asyncio.create_task(come_back()))

    def is_back(self) -> None:
        self.t.gaps[-1]["to"] = self._ref = self.t.now()
        self._next_tick = self._sound_at = None


def _microphone(chunk: bytes) -> str:
    return json.dumps({"type": "session.input_audio.append",
                       "audio": base64.b64encode(chunk).decode()})


class _Remembers(InMemoryMemories):
    """Records in memory, with the sentence they practised after the last talk."""

    say_again: str | None = None

    async def load(self, learner_id) -> LearnerMemory:
        return replace(await super().load(learner_id), say_again=self.say_again)


def learner_of(talk: talks.Talk, tutor: str) -> tuple[Learner, _Remembers, object]:
    learner = brain_probe.probe_learner(level=talk.level)
    given = {"timezone": "Europe/Berlin", "preferences": learner.preferences.model_copy(
        update={"tutor": tutor_named(tutor).id})}
    if talk.jobs:
        given |= {"exam": Exam.DTZ, "target_date":
                  (datetime.now(UTC) + timedelta(days=talks.EXAM_IN_DAYS)).date()}
    learner = learner.model_copy(update=given)
    keys = tuple(dict.fromkeys(s.key for x in talk.lines for s in x.slips))
    seeded, history = brain_probe.seeded(learner.id, keys)
    memories = _Remembers()
    vars(memories).update(vars(seeded))
    memories.say_again = talks.PRACTISED if talk.jobs else None
    return learner, memories, history


async def one_talk(talk: talks.Talk, sounds: Sequence[talks.Sound], folder: Path, settings,
                   *, model, tutor: str = "nico", can: str = "",
                   voice: Callable[[talks.Say], talks.Sound] | None = None) -> dict:
    """Runs it, writes it down, and gives back what was written. `voice` makes the
    sound of a line that is written while it runs."""
    folder.mkdir(parents=True, exist_ok=True)
    settings = settings.model_copy(update={
        "live_debug_log": str((folder / "gpt.log").resolve()), "live_debug_audio": True,
        "brain_enabled": True,
        "free_weekly_live_seconds": talk.week_s or 7 * 24 * 3600,
        "brain_whispers": settings.brain_whispers or talk.week_s is not None})
    if can and hasattr(settings, "features"):  # what the phone can show is switched on
        settings = settings.model_copy(update={
            "features": [*settings.features, *can.split(",")]})
    t = Seen()
    texts = brain_probe.CountingModel(model)

    async def writes(sound: talks.Sound) -> talks.Sound:
        try:
            r = await texts.parse(
                NextLine, model=settings.brain_model, instructions=talks.SHE_IS,
                input=f"<talk>\n{t.talk('Nico', 'Mia')}\n</talk>", effort="none",
                timeout=WRITE_S, cache_key="suite-learner")
            text = quote(r.value.german, max_words=20)
            return await asyncio.to_thread(voice, replace(sound.say, text=text.lstrip("- ")))
        except Exception as e:  # then what stands there
            print(f"  {sound.say.name} wasn't written: {e!r}", flush=True)
            return sound

    phone = Phone(sounds, t, writes if voice is not None else None, voice,
                  can_help="help" in can.split(","), stays=talk.week_s is not None)
    learner, memories, history = learner_of(talk, tutor)
    made: list = []

    def brains(*, memory, **more):
        brain = LiveSessionBrain(
            memory=memory if isinstance(memory, LearnerMemory) else UNLOADED,
            repo=memories, model=texts, settings=settings, **more)
        made.append(brain)
        return brain_probe.Watched(brain, t)

    async def route(socket: Connection, **asked) -> None:
        given = {
            "websocket": socket, "learner": learner, "settings": settings,
            "learners": brain_probe.FixedHistory(history),
            "recorders": lambda learner, start, call=None: NullRecorder(),
            "brains": brains, "memories": memories, "reviews": None,
            "content": ContentCache(), "topics": InMemoryTopics(InMemoryMemories()),
            "calls": calls, "running": running, "can_resume": True, "can_call": True, **asked}
        takes = inspect.signature(live_route.live).parameters
        if "extras" in takes:
            from app.live.extras import get_extras
            given |= {"extras": get_extras(), "can": ",".join(filter(None, ("call", can)))}
        await live_route.live(**given)

    calls, running = InMemoryCallLog(), RunningCalls()
    phone.dial = lambda line: route(Connection(phone, first=False), resume=line, away=GAP_S)
    try:
        await asyncio.wait_for(route(Connection(phone, first=True)), brain_probe.RUN_CAP_S)
    except TimeoutError:
        t.route_error = {"error": f"cut off after {brain_probe.RUN_CAP_S} s"}
    finally:
        for task in phone.dialling:
            task.cancel()
        await asyncio.gather(*phone.dialling, return_exceptions=True)
    out = brain_probe.report(t, settings, folder, made[0] if made else None)
    out |= {
        "talk": talk.name, "tutor": tutor, "level": talk.level,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "loud": [round(x, 3) for x in t.loud], "gaps": t.gaps,
        "ahead_s": round(t.ahead, 2),
        "said": [(round(at, 2), x) for at, x in t.tutor_text],
        "app_events": t.app_events, "taps": phone.taps, "stalls": phone.stalls,
        "week_s": talk.week_s,
        "text_models": {"calls": texts.calls,
                        "cost_usd": {k: round(v, 5) for k, v in texts.cost.items()}},
    }
    (folder / "run.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return out
