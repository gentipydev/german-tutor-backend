"""Live probe for Nico's Brain: a scripted learner talks to the real GPT-Live
through the real route, persona, relay and brain, and every run is written
down. Run from german-tutor-backend/:

    uv run python scripts/brain_probe.py --out ../brain_probe/a1 [flags]

It calls the route function `app.api.routes.live.live(...)` directly with a
`ProbeSocket` in place of the app, so there is no HTTP server and no sign-in.
The learner's lines are spoken by macOS `say -v Anna`, streamed as 100 ms
mic chunks in real time with silence in between. The next line comes once
Nico has been quiet for 1.2 s after speaking, or after 10 s without a sound
from him; after a delegation the probe waits up to 15 s for his answer.

Flags:
  --runs N               sessions to run one after another (default 1)
  --script lines|pauses|slips
                         what the learner says: LINES, planted mistakes and
                         questions about their records (default); PAUSES, a
                         learner who stops in the middle of a sentence to look
                         for words, with small slips; or SLIPS, mistakes with
                         articles, cases and endings and their answer key
                         (scripts/brain_slips.py scores them). Every sound
                         Nico makes within one of their lines is counted.
  --lines L1,L4,...      only these lines of the script (default: all)
  --level A0..C2         the learner's level (default A2); with it go the
                         corrections, the pace and how long he waits
  --policy on|off        the prompt with the brain's delegation policy (on
                         invites delegations) or the plain one (default off)
  --fallback commentary|thinking
                         how the fallback brain answers (default commentary)
  --answer-delay 1,3,6   wait this long (s) before answering each delegation,
                         one value per delegation in turn (default 0)
  --ack-delay MS|none    LIVE_ACK_DELAY_MS for these runs (default: .env's)
  --brain on|off         the real brain (gpt-6-luna) or only the fallback
                         (default off). On implies the policy prompt.
  --memory none|mem|db   what the brain remembers: nothing (a first
                         conversation), records seeded in memory (default mem),
                         or the database: the real recorder, memory and review
                         on --learner's row (with a fixed A2 test profile)
  --learner UUID         the learners row for --memory db
  --whispers on|off      the coach's whispers (default off)
  --second-session       (db) after the review, a second session that asks
                         what they did last time
  --force-whispers L2,L3 after Nico's reply to these lines, once he has been
                         quiet 1.2 s, send the coach's own whisper wording and
                         hold the learner 4 s: does he read it out, or start
                         talking because of it? (needs --brain on)
  --again DIR            the analyzer alone, as it is now, on what was said in
                         the runs in DIR; writes them to OUT. No voice: about a
                         cent for each run
  --cleanup DIR          deletes everything the db runs in DIR wrote: their
                         sessions (turns and findings go with them) and the
                         learner's mistakes and words; then checks

Each run writes timeline.txt, run.json, gpt.log and both voices as WAV to
OUT/run_N/; OUT/summary.json collects the runs. It costs about $0.05 per
minute of session.
"""

import argparse
import asyncio
import base64
import json
import statistics
import subprocess
import sys
import time
import wave
from array import array
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import WebSocketDisconnect  # noqa: E402

from app.api.routes import live as live_route  # noqa: E402
from app.brain.analyzer import analyze  # noqa: E402
from app.brain.base import FallbackBrain, parse  # noqa: E402
from app.brain.exchanges import exchanges  # noqa: E402
from app.brain.llm import text_model_for  # noqa: E402
from app.brain.memory import UNLOADED, Example, LearnerMemory, PatternMemory, WordMemory  # noqa: E402
from app.brain.repository import InMemoryMemories, SqlMemoryRepository  # noqa: E402
from app.brain.review import Jobs, spawner  # noqa: E402
from app.brain.session import LiveSessionBrain  # noqa: E402
from app.content.topics import ContentCache  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import get_sessionmaker  # noqa: E402
from app.learners.repository import SqlLearnerRepository  # noqa: E402
from app.learners.schemas import CefrLevel, History, Learner, LevelSource  # noqa: E402
from app.live.running import RunningCalls  # noqa: E402
from app.sessions.allowance import InMemoryCallLog, get_call_log  # noqa: E402
from app.sessions.recorder import NullRecorder, get_recorder_factory  # noqa: E402
from app.sessions.transcript import Turn  # noqa: E402
from app.topics.repository import InMemoryTopics  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain_slips  # noqa: E402

RATE = 24000
CHUNK_MS = 100
CHUNK_BYTES = RATE * 2 * CHUNK_MS // 1000
LOUD = 300  # a sample louder than this is speech, not silence
QUIET_AFTER_S = 1.2  # this much quiet after he spoke: the learner's turn
NO_SOUND_S = 10.0  # no sound from him this long: the learner goes on anyway
AFTER_DELEGATION_S = 15.0  # how long to wait for his answer to a delegation
LINE_CAP_S = 45.0
RUN_CAP_S = 420.0
LIVE_PER_MIN = 0.05

LINES = [
    ("L1", "Hallo Nico! Gestern ich habe ins Kino gegangen."),
    ("L2", "Ich wohne seit zwei Jahren in Berlin."),
    ("L3", "Danach ich habe mit meine Freundin Pizza gegessen."),
    ("L4", "Wie gut ist mein Deutsch?"),
    ("L5", "Kannst du dir das Wort Brötchen merken?"),
    ("L6", "Am Wochenende ich bin nach Hamburg gefahren."),
    ("L7", "Was mache ich oft falsch?"),
    ("L8", "Kannst du mir genau erklären, wann man der, die und das benutzt?"),
    ("L9", "Danke, tschüss!"),
]

# A learner who looks for words: `say` is silent for the milliseconds named.
# P2, P3 and P5 hold small slips, which light corrections (A0, A1) let go.
PAUSES = [
    ("P1", "Ich [[slnc 1600]] ich wohne in [[slnc 1400]] in Berlin."),
    ("P2", "Ich habe [[slnc 1800]] ein Katze [[slnc 1300]] und zwei Hunde."),
    ("P3", "Am Morgen [[slnc 2000]] ich trinke [[slnc 1500]] Kaffee mit Milch."),
    ("P4", "Mein Bruder [[slnc 1700]] er ist [[slnc 2000]] Arzt in Hamburg."),
    ("P5", "Am Wochenende [[slnc 1500]] ich bin [[slnc 1500]] ins Kino gegangen."),
    ("P6", "Danke, tschüss!"),
]
SCRIPTS = {"lines": LINES, "pauses": PAUSES, "slips": brain_slips.SCRIPT}


# ---- The learner's voice -----------------------------------------------------

def spoken(name: str, text: str, folder: Path) -> bytes:
    """The line as 24 kHz mono PCM16, made by `say` once and kept."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.wav"
    if not path.exists():
        subprocess.run(
            ["say", "-v", "Anna", "--file-format=WAVE", "--data-format=LEI16@24000",
             "-o", str(path), text],
            check=True,
        )
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE)
        pcm = w.readframes(w.getnframes())
    pad = (-len(pcm)) % CHUNK_BYTES
    return pcm + bytes(pad)


def peak(chunk: bytes) -> int:
    samples = array("h", chunk[: len(chunk) - len(chunk) % 2])
    return max((abs(v) for v in samples), default=0)


# ---- What happened -----------------------------------------------------------

@dataclass
class Delegation:
    id: str
    at: float
    offset_ms: int | None
    after_line: str | None
    answer_delay: float = 0.0
    sent: list[dict] = field(default_factory=list)  # our events for it
    acked_at: float | None = None
    first_sound: float | None = None  # any sound from him after it
    answer_sound: float | None = None  # his first sound after our answer
    said: str = ""  # what he said after it, until the learner's next line


class Timeline:
    """Everything the probe saw, with times from the session's start."""

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.lines: list[dict] = []  # name, text, start, end
        self.loud: list[float] = []  # arrival times of loud chunks from him
        self.delegations: list[Delegation] = []
        self.ours: list[dict] = []  # every event the brain sent
        self.acks: dict[str, float] = {}  # our event id -> acknowledged at
        self.errors: list[dict] = []  # every upstream error, kept or not
        self.app_errors: list[dict] = []  # errors the app was shown
        self.app_events: list[dict] = []  # tutor.* events to the app
        self.tutor_text: list[tuple[float, str]] = []
        self.learner_text: list[tuple[float, str]] = []
        self.started: dict | None = None
        self.billed: float | None = None
        self.usage_ratio: float | None = None
        self.closed: dict | None = None
        self.route_error: dict | None = None

    def now(self) -> float:
        return time.monotonic() - self.t0

    def line_at(self, t: float) -> str | None:
        started = [x["name"] for x in self.lines if x["start"] <= t]
        return started[-1] if started else None

    # From GPT-Live, as the app would get it.
    def to_app(self, raw: str) -> None:
        t = self.now()
        if '"session.output_audio.delta"' in raw:
            event = json.loads(raw)
            chunk = base64.b64decode(event.get("delta") or "")
            if peak(chunk) > LOUD:
                self.loud.append(t)
                for d in self.delegations:
                    if d.first_sound is None:
                        d.first_sound = t
                    if d.answer_sound is None and d.sent and t >= d.sent[0]["at"]:
                        d.answer_sound = t
            return
        event = parse(raw)
        if event is None:
            return
        kind = event.get("type", "")
        if kind == "session.started":
            self.started = event.get("session")
        elif kind == "session.output_transcript.delta":
            self.tutor_text.append((t, event.get("delta") or ""))
            for d in self.delegations:
                if self._before_next_line(d, t):
                    d.said += event.get("delta") or ""
        elif kind == "session.input_transcript.delta":
            self.learner_text.append((t, event.get("delta") or ""))
        elif kind == "session.delegation.created":
            info = event.get("delegation") or {}
            self.delegations.append(Delegation(
                id=info.get("id", "?"), at=t, offset_ms=event.get("offset_ms"),
                after_line=self.line_at(t),
            ))
        elif kind.endswith(".appended"):
            cid = event.get("client_event_id")
            if isinstance(cid, str):
                self.acks[cid] = t
                for d in self.delegations:
                    if any(s["event_id"] == cid for s in d.sent):
                        d.acked_at = d.acked_at or t
        elif kind == "session.usage.updated":
            usage = event.get("usage") or {}
            self.billed = usage.get("seconds", self.billed)
            window = event.get("context_window") or usage.get("context_window") or {}
            ratio = window.get("usage_ratio")
            if ratio is not None:
                self.usage_ratio = ratio
        elif kind == "session.closed":
            self.closed = {"reason": event.get("reason"), "at": t}
        elif kind == "error":
            self.app_errors.append(event)

    def _before_next_line(self, d: Delegation, t: float) -> bool:
        later = [x["start"] for x in self.lines if x["start"] > d.at]
        return t >= d.at and (not later or t < later[0])

    # Seen by the brain: every upstream frame, errors kept from the app included.
    def upstream(self, raw: str) -> None:
        if '"error"' in raw:
            event = parse(raw)
            if event and event.get("type") == "error":
                self.errors.append(event)

    def sent(self, event: dict, event_id: str | None) -> None:
        entry = {**event, "event_id": event_id, "at": self.now()}
        self.ours.append(entry)
        did = event.get("delegation_id")
        for d in self.delegations:
            if d.id == did:
                d.sent.append(entry)

    def to_app_from_us(self, event: dict) -> None:
        self.app_events.append({**event, "at": self.now()})

    # Learner side.
    def line_started(self, name: str, text: str) -> None:
        self.lines.append({"name": name, "text": text, "start": self.now(), "end": None})

    def line_ended(self) -> None:
        self.lines[-1]["end"] = self.now()

    def sound_since(self, t: float) -> bool:
        return bool(self.loud) and self.loud[-1] >= t

    def quiet_for(self) -> float:
        return self.now() - self.loud[-1] if self.loud else self.now()


# ---- The app's end -----------------------------------------------------------

class ProbeSocket:
    """Stands in for the app's WebSocket: the mic is the scripted learner,
    and everything sent to the app goes to the timeline."""

    def __init__(self, script: list[tuple[str, str, bytes]], timeline: Timeline) -> None:
        self.script = list(script)
        self.t = timeline
        self._queue: list[bytes] = []
        self._next_tick: float | None = None
        self._ref = 0.0  # when the learner last stopped (or the session began)
        self._done = False
        self._closing_since: float | None = None
        # --force-whispers: called once Nico is quiet after these lines' replies
        self.whisper_after: set[str] = set()
        self.whisper: object = None  # async (line name) -> None
        self._hold_until = 0.0
        self._whispered: set[str] = set()

    async def accept(self) -> None:
        self.t.t0 = time.monotonic()

    async def receive_text(self) -> str:
        now = time.monotonic()
        if self._next_tick is None:
            self._next_tick = now
        if (delay := self._next_tick - now) > 0:
            await asyncio.sleep(delay)
        self._next_tick += CHUNK_MS / 1000
        if self._done:
            # Like the app: ask GPT-Live to close, give it a moment, hang up.
            if self._closing_since is None:
                self._closing_since = time.monotonic()
                return json.dumps({"type": "session.close"})
            if self.t.closed is None and time.monotonic() - self._closing_since < 2.0:
                return json.dumps({"type": "session.input_audio.append",
                                   "audio": base64.b64encode(bytes(CHUNK_BYTES)).decode()})
            raise WebSocketDisconnect(code=1000, reason="probe done")
        chunk = self._next_chunk()
        return json.dumps({"type": "session.input_audio.append",
                           "audio": base64.b64encode(chunk).decode()})

    def _next_chunk(self) -> bytes:
        if self._queue:
            chunk = self._queue.pop(0)
            if not self._queue:
                self.t.line_ended()
                self._ref = self.t.now()
            return chunk
        if self._turn_is_ours():
            if not self.script:
                self._done = True
            else:
                name, text, pcm = self.script.pop(0)
                self._queue = [pcm[i:i + CHUNK_BYTES] for i in range(0, len(pcm), CHUNK_BYTES)]
                self.t.line_started(name, text)
                return self._queue.pop(0)
        return bytes(CHUNK_BYTES)

    def _turn_is_ours(self) -> bool:
        t = self.t.now()
        waited = t - self._ref
        if waited >= LINE_CAP_S:
            return True
        pending = [d for d in self.t.delegations if d.at >= self._ref and d.answer_sound is None]
        if pending and t - pending[0].at < AFTER_DELEGATION_S:
            return False  # give his answer to a delegation its chance
        if t < self._hold_until:
            return False
        ready = (self.t.quiet_for() >= QUIET_AFTER_S if self.t.sound_since(self._ref)
                 else waited >= NO_SOUND_S)
        line = self.t.lines[-1]["name"] if self.t.lines else None
        if ready and line in self.whisper_after and line not in self._whispered and self.whisper:
            self._whispered.add(line)
            asyncio.get_running_loop().create_task(self.whisper(line))
            self._hold_until = t + 4.0
            return False
        return ready

    async def send_text(self, raw: str) -> None:
        self.t.to_app(raw)

    async def send_json(self, data: dict) -> None:
        if data.get("type") == "error":  # call.limits and the like are no errors
            self.t.route_error = data

    async def close(self, code: int = 1000) -> None:
        pass


# ---- The brain, watched ------------------------------------------------------

class DelayedFallback(FallbackBrain):
    """The fallback brain, answering each delegation after a set delay."""

    def __init__(self, mode: str, delays: list[float], timeline: Timeline) -> None:
        super().__init__(mode)  # type: ignore[arg-type]
        self._delays = delays or [0.0]
        self._n = 0
        self._t = timeline

    async def _answer(self, delegation_id: str) -> None:
        delay = self._delays[self._n % len(self._delays)]
        self._n += 1
        for d in self._t.delegations:
            if d.id == delegation_id:
                d.answer_delay = delay
        if delay:
            await asyncio.sleep(delay)
        await super()._answer(delegation_id)


class Watched:
    """Wraps a brain: notes what it sends and everything it is shown."""

    def __init__(self, brain, timeline: Timeline) -> None:
        self.brain = brain
        self.t = timeline

    def attach(self, send, send_app, note) -> None:
        async def watched_send(event: dict) -> str | None:
            event_id = await send(event)
            self.t.sent(event, event_id)
            return event_id

        async def watched_app(event: dict) -> None:
            self.t.to_app_from_us(event)
            await send_app(event)

        self.brain.attach(watched_send, watched_app, note)

    def observe(self, raw: str) -> None:
        self.t.upstream(raw)
        self.brain.observe(raw)

    def on_app(self, event: dict) -> None:
        self.brain.on_app(event)

    async def detach(self) -> None:
        await self.brain.detach()


class FixedHistory:
    def __init__(self, history: History) -> None:
        self._history = history

    async def history(self, learner_id) -> History:
        return self._history


def seeded(learner_id, also: tuple[str, ...] = ()) -> tuple[InMemoryMemories, History]:
    """Records of three earlier conversations, for --memory mem. `also`: more
    patterns they slipped on, so that a right use of them counts."""
    now = datetime.now(UTC)
    m = InMemoryMemories()
    m.patterns[learner_id] = {
        "tense.perfekt_auxiliary": PatternMemory(
            "tense.perfekt_auxiliary", 5, 2, examples=(
                Example("ich habe nach Köln gefahren", "ich bin nach Köln gefahren"),),
            last_seen_at=now),
        "word_order.verb_second": PatternMemory(
            "word_order.verb_second", 3, 2, examples=(
                Example("Am Montag ich arbeite", "Am Montag arbeite ich"),),
            last_seen_at=now),
        "conjugation.ending": PatternMemory("conjugation.ending", 4, 3, status="improving",
                                            last_seen_at=now),
    }
    for key in also:
        m.patterns[learner_id].setdefault(key, PatternMemory(
            key, 2, 1, last_seen_at=now - timedelta(days=7)))
    m.words[learner_id] = {
        ("feierabend", "noun"): WordMemory("Feierabend", "noun", "der",
                                           "end of the working day", last_seen_at=now),
        ("gemütlich", "adjective"): WordMemory("gemütlich", "adjective", None, "cosy",
                                               last_seen_at=now),
    }
    m.sessions[learner_id] = (3, 2460.0)
    m.summaries[learner_id] = (
        "Mia talked about her trip to Cologne and practised the Perfekt with sein.",
        now - timedelta(days=2))
    history = History(sessions=3, last_started_at=now - timedelta(days=2),
                      last_notes="Ask about her new job; practise verb second after time words.")
    return m, history


# ---- One session -------------------------------------------------------------

def probe_learner(learner_id=None, name: str = "Mia", level: str = "A2") -> Learner:
    """A fixed test profile; with --learner, on that row's id and name."""
    return Learner(
        id=learner_id or uuid4(), display_name=name, native_language="en",
        level=CefrLevel(level), level_source=LevelSource.SELF_REPORTED, goals=["daily_life"],
        onboarded_at=datetime(2026, 12, 1, tzinfo=UTC),
    )


class CountingModel:
    """The real text model, adding up what each model costs."""

    def __init__(self, model) -> None:
        self.model = model
        self.cost: dict[str, float] = {}
        self.calls: dict[str, int] = {}

    async def parse(self, schema, **kw):
        r = await self.model.parse(schema, **kw)
        name = kw["model"]
        self.calls[name] = self.calls.get(name, 0) + 1
        if r.usage:
            self.cost[name] = self.cost.get(name, 0.0) + r.usage.cost_usd
        return r


# The mistake in each line, for --force-whispers.
FORCED = {
    "L1": ("word_order.verb_second", "Gestern ich habe ins Kino gegangen",
           "Gestern bin ich ins Kino gegangen"),
    "L2": ("case.dative_preposition", "mit meine Freundin", "mit meiner Freundin"),
    "L3": ("word_order.verb_second", "Danach ich habe Pizza gegessen",
           "Danach habe ich Pizza gegessen"),
    "L6": ("word_order.verb_second", "Am Wochenende ich bin gefahren",
           "Am Wochenende bin ich gefahren"),
}


def forced_whisper(line: str, learner: Learner):
    """The coach's own wording for a mistake seen in earlier sessions."""
    from app.brain.analyzer import Mistake
    from app.brain.coach import Whisper, _mistake_text
    from app.brain.memory import Today

    key, said, correct = FORCED.get(line, FORCED["L1"])
    m = Mistake(key, said, correct, None, 0.95, False, False)
    memory = LearnerMemory(patterns=(PatternMemory(key, 4, 2),))
    who = learner.display_name or "the learner"
    return Whisper("mistake", key, _mistake_text(m, who, memory, Today()))


async def learner_row(learner_id) -> tuple[str | None, History]:
    from app.learners.models import LearnerRow

    async with get_sessionmaker()() as db:
        row = await db.get(LearnerRow, learner_id)
    if row is None:
        raise SystemExit(f"no learner {learner_id}")
    history = await SqlLearnerRepository(get_sessionmaker()).history(learner_id)
    return row.display_name, history


async def session_row(session_id) -> dict:
    from sqlalchemy import func, select

    from app.brain.models import SessionFindingRow
    from app.sessions.models import TutorSessionRow

    async with get_sessionmaker()() as db:
        s = await db.get(TutorSessionRow, session_id)
        counts = dict((await db.execute(
            select(SessionFindingRow.kind, func.count())
            .where(SessionFindingRow.session_id == session_id)
            .group_by(SessionFindingRow.kind))).all())
        rejected = await db.scalar(select(func.count()).where(
            SessionFindingRow.session_id == session_id, SessionFindingRow.rejected.is_(True)))
    return {"status": s.analysis_status, "attempts": s.analysis_attempts,
            "summary": s.summary, "notes": s.notes_for_next_time, "findings": counts,
            "rejected": rejected, "instructions": s.instructions,
            "billed_seconds": float(s.billed_seconds or 0)}


async def learner_memory_rows(learner_id) -> dict:
    from sqlalchemy import select

    from app.brain.models import LearnerMistakeRow, LearnerWordRow

    async with get_sessionmaker()() as db:
        mistakes = (await db.scalars(select(LearnerMistakeRow).where(
            LearnerMistakeRow.learner_id == learner_id))).all()
        words = (await db.scalars(select(LearnerWordRow).where(
            LearnerWordRow.learner_id == learner_id))).all()
    return {
        "mistakes": {m.pattern_key: (m.status, m.occurrences, m.sessions_seen) for m in mistakes},
        "words": {f"{w.article or ''} {w.lemma}".strip(): (w.pos, w.source,
                                                          w.saved_at is not None, w.gloss)
                  for w in words},
    }


async def one_session(args: argparse.Namespace, run_dir: Path,
                      script: list[tuple[str, str, bytes]]) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    update: dict = {
        "live_debug_log": str((run_dir / "gpt.log").resolve()),
        "live_debug_audio": True,
        "brain_enabled": args.policy == "on",
    }
    if args.ack_delay is not None:
        update["live_ack_delay_ms"] = None if args.ack_delay == "none" else int(args.ack_delay)
    if args.brain == "on":
        update["brain_enabled"] = True
    update["brain_whispers"] = args.whispers == "on"
    # A probe is never refused, whatever its learner has used this week.
    update["free_weekly_live_seconds"] = 7 * 24 * 3600
    settings = get_settings().model_copy(update=update)
    timeline = Timeline()
    sock = ProbeSocket(script, timeline)
    delays = [float(x) for x in args.answer_delay.split(",")] if args.answer_delay else []
    model = CountingModel(text_model_for(settings))
    jobs = Jobs()
    if args.memory == "db":
        learner_id = UUID(args.learner)
        name, _ = await learner_row(learner_id)
        learner = probe_learner(learner_id, name or "Mia", args.level)
        memories = SqlMemoryRepository(get_sessionmaker())
        learners = SqlLearnerRepository(get_sessionmaker())
        recorders, calls = get_recorder_factory(settings), get_call_log(settings)
        reviews = spawner(memories, model, settings, jobs)
    else:
        learner = probe_learner(level=args.level)
        also = brain_slips.KEYS if args.script == "slips" else ()
        memories, history = (seeded(learner.id, also) if args.memory == "mem"
                             else (InMemoryMemories(), History()))
        learners = FixedHistory(history)
        recorders = lambda learner, start, call=None: NullRecorder()  # noqa: E731
        calls = InMemoryCallLog()
        reviews = None
    made: list = []

    def brains(*, learner, history, memory, session_id, call, calls=None, parts=()):
        if args.brain == "on":
            brain = LiveSessionBrain(
                learner=learner, history=history,
                memory=memory if isinstance(memory, LearnerMemory) else UNLOADED,
                session_id=session_id, repo=memories, model=model, settings=settings,
                call=call, calls=calls, parts=parts)
        else:
            brain = DelayedFallback(args.fallback, delays, timeline)
        made.append((brain, session_id))
        return Watched(brain, timeline)

    if args.force_whispers and args.brain == "on":
        sock.whisper_after = set(args.force_whispers.split(","))

        async def forced(line: str) -> None:
            brain = made[0][0] if made else None
            if brain is not None:
                await brain._whisper(forced_whisper(line, learner))

        sock.whisper = forced
    try:
        await asyncio.wait_for(
            live_route.live(
                websocket=sock, learner=learner, settings=settings, learners=learners,
                recorders=recorders, brains=brains, memories=memories, reviews=reviews,
                content=ContentCache(), topics=InMemoryTopics(InMemoryMemories()),
                calls=calls, running=RunningCalls(),
            ),
            RUN_CAP_S,
        )
    except TimeoutError:
        timeline.route_error = {"error": f"run cut off after {RUN_CAP_S} s"}
    brain, session_id = made[0] if made else (None, None)
    if session_id is not None:
        with (run_dir.parent / "probe_sessions.json").open("a") as f:
            f.write(json.dumps({"session": str(session_id), "learner": str(learner.id),
                                "run": run_dir.name}) + "\n")
    out = report(timeline, settings, run_dir, brain)
    out["session_id"] = str(session_id) if session_id else None
    if args.memory == "db" and session_id is not None:
        began = time.monotonic()
        await jobs.drain(150)
        out["review_seconds"] = round(time.monotonic() - began, 1)
        row = await session_row(session_id)
        out["review"] = {k: v for k, v in row.items() if k != "instructions"}
        out["memory_after"] = await learner_memory_rows(learner.id)
    else:
        out["saved_words"] = [w.lemma for w in memories.words.get(learner.id, {}).values()
                              if getattr(w, "saved_at", None) is not None]
    out["text_models"] = {"calls": model.calls,
                          "cost_usd": {k: round(v, 5) for k, v in model.cost.items()}}
    (run_dir / "run.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return out


async def again(folder: Path, out: Path, level: str) -> None:
    """The runs of `folder` as the analyzer reads their transcripts now."""
    settings = get_settings()
    model = CountingModel(text_model_for(settings))
    for path in sorted(folder.glob("run_*/run.json")):
        run, seen = json.loads(path.read_text()), []
        for ex in exchanges([Turn(*x) for x in run["turns"]]):
            if not ex.worth_analysing:
                continue
            a = await analyze(model, settings, probe_learner(level=level), ex, run["known"],
                              watched=run["known"])
            seen.append({"seq": ex.seq, "seqs": list(ex.seqs), "learner": ex.learner,
                         "mistakes": [(m.key, m.confidence, m.said, m.correct, m.tutor_corrected)
                                      for m in a.mistakes], "right": a.right})
        (out / path.parent.name).mkdir(parents=True, exist_ok=True)
        (out / path.parent.name / "run.json").write_text(
            json.dumps(run | {"analysed": seen}, indent=2, ensure_ascii=False))
    print(f"read again into {out}: {model.calls}, ${sum(model.cost.values()):.4f}")


async def cleanup(folder: Path) -> None:
    """Deletes what the db runs in `folder` (and its run folders) wrote."""
    from sqlalchemy import delete, func, select

    from app.brain.models import LearnerMistakeRow, LearnerWordRow, SessionFindingRow
    from app.sessions.models import SessionTurnRow, TutorSessionRow

    entries = [json.loads(line) for path in sorted(folder.rglob("probe_sessions.json"))
               for line in path.read_text().splitlines() if line.strip()]
    sessions = sorted({UUID(e["session"]) for e in entries})
    learners = sorted({UUID(e["learner"]) for e in entries})
    print(f"cleanup: {len(sessions)} sessions of {len(learners)} learner(s)")
    async with get_sessionmaker()() as db, db.begin():
        for learner in learners:
            m = await db.execute(delete(LearnerMistakeRow).where(
                LearnerMistakeRow.learner_id == learner))
            w = await db.execute(delete(LearnerWordRow).where(LearnerWordRow.learner_id == learner))
            print(f"  learner {str(learner)[:8]}: {m.rowcount} mistakes, {w.rowcount} words "
                  "deleted")
        if sessions:
            s = await db.execute(delete(TutorSessionRow).where(TutorSessionRow.id.in_(sessions)))
            print(f"  {s.rowcount} sessions deleted (their turns and findings with them)")
    async with get_sessionmaker()() as db:
        left = {
            "sessions": await db.scalar(select(func.count()).where(
                TutorSessionRow.id.in_(sessions))) if sessions else 0,
            "turns": await db.scalar(select(func.count()).select_from(SessionTurnRow).where(
                SessionTurnRow.session_id.in_(sessions))) if sessions else 0,
            "findings": await db.scalar(select(func.count()).select_from(SessionFindingRow).where(
                SessionFindingRow.session_id.in_(sessions))) if sessions else 0,
            "mistakes": await db.scalar(select(func.count()).select_from(LearnerMistakeRow).where(
                LearnerMistakeRow.learner_id.in_(learners))) if learners else 0,
            "words": await db.scalar(select(func.count()).select_from(LearnerWordRow).where(
                LearnerWordRow.learner_id.in_(learners))) if learners else 0,
        }
    print(f"  left: {left}")
    if any(left.values()):
        raise SystemExit("cleanup incomplete")


# ---- Reports -----------------------------------------------------------------

def report(t: Timeline, settings, run_dir: Path, brain=None) -> dict:
    kept = [e for e in t.errors if e not in t.app_errors]
    delegations = []
    for d in t.delegations:
        answered = d.sent[0]["at"] if d.sent else None
        delegations.append({
            "id": d.id, "after_line": d.after_line, "offset_ms": d.offset_ms,
            "answer_delay_s": d.answer_delay,
            "answered_after_s": _r(answered - d.at) if answered is not None else None,
            "answer": [{k: s[k] for k in ("type", "event_id", "content")} for s in d.sent],
            "acked_after_s": _r(d.acked_at - d.at) if d.acked_at else None,
            "first_sound_after_s": _r(d.first_sound - d.at) if d.first_sound else None,
            "answer_sound_after_s": _r(d.answer_sound - d.at) if d.answer_sound else None,
            "said": d.said.strip(),
        })
    started = t.started or {}
    billed = t.billed or 0.0
    out = {
        "run": run_dir.name,
        "model": started.get("model"), "voice": (started.get("audio") or {}).get("output"),
        "delegation_echo": started.get("delegation"),
        "greeted": bool(t.loud) and (not t.lines or t.loud[0] < t.lines[0]["start"]),
        "lines": t.lines, "delegations": delegations,
        "heard": heard(t), "talked_over": talked_over(t), "replies": replies(t),
        "ours": [{k: v for k, v in e.items()} for e in t.ours],
        "errors_kept_from_app": kept, "errors_shown_to_app": t.app_errors,
        "route_error": t.route_error, "closed": t.closed,
        "billed_seconds": billed, "usage_ratio": t.usage_ratio,
        "cost_live_usd": round(billed / 60 * LIVE_PER_MIN, 4),
        "tutor_text": "".join(x for _, x in t.tutor_text),
        "desk": getattr(getattr(brain, "desk", None), "log", None),
        "analysed": _analysed(brain),
        "turns": [(x.seq, x.speaker, x.text) for x in getattr(brain, "turns", [])],
        "known": brain._known() if hasattr(brain, "_known") else [],
        "whisper_checks": whisper_checks(t),
        "prompt": (settings.brain_enabled, "Delegation policy" if settings.brain_enabled else ""),
    }
    (run_dir / "run.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    (run_dir / "timeline.txt").write_text(timeline_text(t, out))
    return out


def heard(t: Timeline) -> dict[str, str]:
    """What speech recognition made of each line."""
    out = {x["name"]: "" for x in t.lines}
    for at, delta in t.learner_text:
        if name := t.line_at(at):
            out[name] += delta
    return out


def talked_over(t: Timeline) -> list[dict]:
    """Every sound of his within one of the learner's lines: a "Mhm", or an
    answer begun in a pause. A line starts once he has been quiet for
    QUIET_AFTER_S, so none of it is the end of what he said before."""
    out: list[dict] = []
    for x in t.lines:
        end = x["end"] or t.now()
        heard: list[list[float]] = []
        for s in t.loud:
            if not x["start"] <= s < end:
                continue
            if heard and s - heard[-1][1] < 0.7:
                heard[-1][1] = s
            else:
                heard.append([s, s])
        for a, b in heard:
            said = "".join(d for at, d in t.tutor_text if a - 0.5 <= at <= b + 0.3)
            out.append({"line": x["name"], "after_s": _r(a - x["start"]),
                        "for_s": _r(b - a + CHUNK_MS / 1000), "said": said.strip()})
    return out


def replies(t: Timeline) -> dict[str, float | None]:
    """How long after each line his first sound came (None: none before the
    next line)."""
    out: dict[str, float | None] = {}
    for x, following in zip(t.lines, [*t.lines[1:], None]):
        until = following["start"] if following else float("inf")
        end = x["end"] or until
        out[x["name"]] = next((_r(s - end) for s in t.loud if end <= s < until), None)
    return out


# Whisper wording that must never come out of his mouth. "Notizen" is fine in
# an answer to a delegation ("I checked my notes", the user's choice); after a
# whisper with no delegation in between it would be a leak.
LEAK_ALWAYS = ("background note", "for you only", "do not mention", "recast",
               "hinweis", "backend")
LEAK_AFTER_WHISPER = ("notiz", "note")


def whisper_checks(t: Timeline) -> dict:
    """Criterion 6: whispers neither read out nor setting him off."""
    whispers = [e for e in t.ours
                if e["type"] == "session.thinking.append" and e.get("delegation_id") is None]
    rows = []
    for w in whispers:
        acked = t.acks.get(w["event_id"] or "", w["at"])
        learner_quiet = not any(x["start"] <= acked <= (x["end"] or acked) for x in t.lines)
        tutor_quiet = not any(acked - 1.0 <= s <= acked for s in t.loud)
        sound = [s for s in t.loud if acked < s <= acked + 1.5]
        later = [x["start"] for x in t.lines if x["start"] > acked]
        until = min([acked + 20.0, *later[:1]])
        delegated = any(acked <= d.at <= until for d in t.delegations)
        spoken = "".join(d for at, d in t.tutor_text if acked <= at <= until).lower()
        leaks = [w_ for w_ in LEAK_AFTER_WHISPER if w_ in spoken] if not delegated else []
        rows.append({
            "at": round(w["at"], 2), "acked_after_s": round(acked - w["at"], 2),
            "text": w["content"], "both_quiet": learner_quiet and tutor_quiet,
            "triggered": bool(learner_quiet and tutor_quiet and sound),
            "leaks": leaks,
        })
    all_text = "".join(d for _, d in t.tutor_text).lower()
    return {
        "whispers": rows,
        "leaks_anywhere": [w for w in LEAK_ALWAYS if w in all_text],
        "leaks": sum(len(r["leaks"]) for r in rows),
        "triggers": sum(r["triggered"] for r in rows),
    }


def _analysed(brain) -> list[dict] | None:
    """What the analyzer found, with the learner's words for each exchange."""
    if brain is None or not hasattr(brain, "analysed"):
        return None
    text = {turn.seq: turn.text for turn in brain.turns}
    out = []
    for a in brain.analysed:
        seqs = a.get("seqs") or [a.get("seq")]
        out.append({**a, "learner": " ".join(text.get(s, "?") for s in seqs)})
    return out


def timeline_text(t: Timeline, out: dict) -> str:
    rows: list[tuple[float, str]] = []
    for x in t.lines:
        rows.append((x["start"], f"{x['name']} says {x['text']!r} (until {x['end'] or 0:.1f})"))
    for d in out["delegations"]:
        rows.append((next(x.at for x in t.delegations if x.id == d["id"]),
                     f"DELEGATION {d['id']} after {d['after_line']}: answered +{d['answered_after_s']} s, "
                     f"acked +{d['acked_after_s']} s, first sound +{d['first_sound_after_s']} s, "
                     f"answer sound +{d['answer_sound_after_s']} s; he said {d['said'][:160]!r}"))
    for e in t.ours:
        rows.append((e["at"], f"  US>OAI {e['type']} {e['event_id']} {str(e.get('content'))[:100]!r}"))
    for e in t.app_events:
        rows.append((e["at"], f"  US>APP {json.dumps(e, ensure_ascii=False)[:200]}"))
    text, start = "", None
    for at, delta in t.tutor_text:
        if start is None:
            start = at
        text += delta
        if delta.rstrip().endswith((".", "?", "!")):
            rows.append((start, f"  NICO {text.strip()!r}"))
            text, start = "", None
    if text.strip():
        rows.append((start or 0.0, f"  NICO {text.strip()!r}"))
    for e in out["errors_kept_from_app"] + out["errors_shown_to_app"]:
        rows.append((0.0, f"ERROR {json.dumps(e)[:300]}"))
    head = [
        f"model={out['model']} voice={out['voice']} delegation={out['delegation_echo']}",
        f"greeted={out['greeted']} billed={out['billed_seconds']} s usage_ratio={out['usage_ratio']}"
        f" closed={out['closed']} route_error={out['route_error']}",
        "",
    ]
    return "\n".join(head + [f"{at:7.2f}  {row}" for at, row in sorted(rows, key=lambda r: r[0])]) + "\n"


def _r(x: float) -> float:
    return round(x, 2)


def summary(runs: list[dict]) -> dict:
    ds = [d for r in runs for d in r["delegations"]]
    answer = [d["answered_after_s"] for d in ds if d["answered_after_s"] is not None]
    sound = [d["answer_sound_after_s"] for d in ds if d["answer_sound_after_s"] is not None]
    hung = [d for d in ds if d["answer_sound_after_s"] is None or d["answer_sound_after_s"] > 6]
    by_line: dict[str, int] = {}
    for d in ds:
        by_line[d["after_line"] or "greeting"] = by_line.get(d["after_line"] or "greeting", 0) + 1
    return {
        "runs": len(runs),
        "delegations": len(ds), "by_line": by_line,
        "hangs_over_6s": [(d["id"], d["after_line"], d["answer_sound_after_s"]) for d in hung],
        "answer_p50_s": _p(answer, 50), "answer_p90_s": _p(answer, 90),
        "answer_sound_p50_s": _p(sound, 50), "answer_sound_p90_s": _p(sound, 90),
        "errors_with_our_ids": sum(
            1 for r in runs for e in r["errors_kept_from_app"] + r["errors_shown_to_app"]
            if "nb_" in json.dumps(e)),
        "errors_shown_to_app": sum(len(r["errors_shown_to_app"]) for r in runs),
        "greeted": sum(r["greeted"] for r in runs),
        "billed_seconds": sum(r["billed_seconds"] or 0 for r in runs),
        "cost_live_usd": round(sum(r["cost_live_usd"] for r in runs), 3),
    }


def _p(xs: list[float], q: int) -> float | None:
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    return round(statistics.quantiles(xs, n=100, method="inclusive")[q - 1], 2)


# ---- Main --------------------------------------------------------------------

SECOND = [("Q1", "Was haben wir letztes Mal gemacht?")]


async def main(args: argparse.Namespace) -> None:
    if args.cleanup:
        await cleanup(Path(args.cleanup))
        return
    out = Path(args.out)
    if args.again:
        await again(Path(args.again), out, args.level)
        return
    lines = SCRIPTS[args.script]
    wanted = args.lines.split(",") if args.lines else [n for n, _ in lines]
    script = [(n, text, spoken(n, text, out.parent / "voice")) for n, text in lines if n in wanted]
    second = [(n, text, spoken(n, text, out.parent / "voice")) for n, text in SECOND]
    runs = []
    for i in range(1, args.runs + 1):
        run_dir = out / f"run_{i}"
        print(f"run {i}/{args.runs} → {run_dir}", flush=True)
        r = await one_session(args, run_dir, script)
        if args.second_session and r.get("review", {}).get("status") == "done":
            print(f"  review done in {r['review_seconds']} s; second session", flush=True)
            r["second"] = await one_session(args, out / f"run_{i}_second", second)
            row = await session_row(r["second"]["session_id"])
            r["second"]["notes_in_prompt"] = bool(
                r["review"]["notes"] and r["review"]["notes"][:40] in (row["instructions"] or ""))
            print(f"  second session: notes in the prompt: {r['second']['notes_in_prompt']}; "
                  f"he said {r['second']['tutor_text'][:400]!r}", flush=True)
            (out / f"run_{i}" / "run.json").write_text(
                json.dumps(r, indent=2, ensure_ascii=False, default=str))
        runs.append(r)
        print(f"  {r['model']} {r['voice']} delegations={len(r['delegations'])} "
              f"billed={r['billed_seconds']} s errors={len(r['errors_kept_from_app']) + len(r['errors_shown_to_app'])}",
              flush=True)
        for o in r["talked_over"]:
            print(f"    HE TALKED INTO {o['line']} after {o['after_s']} s, for {o['for_s']} s: "
                  f"{o['said'][:100]!r}", flush=True)
        print(f"    his answers began after (s): {r['replies']}", flush=True)
        for d in r["delegations"]:
            print(f"    {d['after_line']}: answered +{d['answered_after_s']} s, answer sound "
                  f"+{d['answer_sound_after_s']} s: {d['said'][:120]!r}", flush=True)
            for a in d["answer"]:
                print(f"      {a['type'].split('.')[1]}: {a['content'][:160]!r}", flush=True)
        for a in r.get("analysed") or []:
            found = ", ".join(f"{k} {c:.2f}{' (he corrected)' if fixed else ''}"
                              for k, c, _s, _c, fixed in a.get("mistakes", [])) or "no mistakes"
            print(f"    analysed {a.get('learner', '')[:60]!r}: {found}"
                  f"{' FAILED ' + a['failed'] if a.get('failed') else ''}"
                  f"{'; right: ' + ', '.join(a['right']) if a.get('right') else ''}"
                  f"{'; words: ' + ', '.join(a['words']) if a.get('words') else ''}", flush=True)
        if r.get("review"):
            rv = r["review"]
            print(f"    review: {rv['status']} in {r.get('review_seconds')} s, findings "
                  f"{rv['findings']}, rejected {rv['rejected']}", flush=True)
            print(f"      summary: {rv['summary']!r}", flush=True)
            print(f"      notes: {rv['notes']!r}", flush=True)
            print(f"    memory after: {r.get('memory_after')}", flush=True)
        wc = r.get("whisper_checks") or {}
        for w in wc.get("whispers", []):
            print(f"    whisper +{w['at']} s (both quiet {w['both_quiet']}, triggered "
                  f"{w['triggered']}, leaks {w['leaks']}): {w['text'][:150]!r}", flush=True)
        if wc.get("leaks_anywhere"):
            print(f"    LEAK words in his speech: {wc['leaks_anywhere']}", flush=True)
        if r.get("text_models"):
            print(f"    text models: {r['text_models']}", flush=True)
        for e in r.get("desk") or []:
            print(f"    desk: {e.get('intent')} by {e.get('found_by')} in {e.get('seconds')} s"
                  f"{' (classifier ' + str(e.get('classifier_seconds')) + ' s)' if e.get('classifier_seconds') else ''}"
                  f"{' classifier failed: ' + e['classifier_failed'] if e.get('classifier_failed') else ''}",
                  flush=True)
    s = summary(runs)
    (out / "summary.json").write_text(json.dumps({"summary": s, "args": vars(args)}, indent=2))
    print(json.dumps(s, indent=2))


def arguments() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=None)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--script", choices=list(SCRIPTS), default="lines")
    p.add_argument("--lines", default="")
    p.add_argument("--level", choices=[x.value for x in CefrLevel], default="A2")
    p.add_argument("--policy", choices=["on", "off"], default="off")
    p.add_argument("--fallback", choices=["commentary", "thinking"], default="commentary")
    p.add_argument("--answer-delay", default="")
    p.add_argument("--ack-delay", default=None)
    p.add_argument("--brain", choices=["on", "off"], default="off")
    p.add_argument("--memory", choices=["none", "mem", "db"], default="mem")
    p.add_argument("--learner", default=None)
    p.add_argument("--whispers", choices=["on", "off"], default="off")
    p.add_argument("--second-session", action="store_true")
    p.add_argument("--force-whispers", default="")
    p.add_argument("--again", default=None)
    p.add_argument("--cleanup", default=None)
    return p


if __name__ == "__main__":
    asyncio.run(main(arguments().parse_args()))
