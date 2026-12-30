"""What the relay needs from a brain, the events a brain sends, and the brain
that only answers delegations.

GPT-Live hands a question it can't answer to the backend with
`session.delegation.created` and then waits, silent, for the answer: a
`session.commentary.append` carrying that delegation's id. Every delegation
must get exactly one answer, or Nico says "Moment…" and goes quiet.
`FallbackBrain` gives that answer without a model or a database, so it runs
even with BRAIN_ENABLED off."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Collection, Coroutine
from typing import Any, Literal, Protocol

log = logging.getLogger(__name__)

# Sends one event to GPT-Live. The relay gives it an `event_id` starting with
# OUR_PREFIX and returns that id, or None if the connection had gone.
SendEvent = Callable[[dict], Awaitable[str | None]]
# Sends one event to the app (tutor.* events).
SendApp = Callable[[dict], Awaitable[None]]
# Writes a line to the session's debug log.
Note = Callable[[str], None]

OUR_PREFIX = "nb_"


class LiveBrain(Protocol):
    def attach(self, send: SendEvent, send_app: SendApp, note: Note) -> None:
        """Called once the session has started; the brain may send from now on."""

    def observe(self, raw: str) -> None:
        """Every text frame GPT-Live sends, as is. Must be cheap and never block."""

    def on_app(self, event: dict) -> None:
        """An event of the app's for us (`FOR_US`, app/live/relay.py). Cheap, too."""

    async def detach(self) -> None:
        """Stops all of the brain's work. Safe to call more than once."""


# ---- What a brain says to GPT-Live ------------------------------------------

# The answer when there's nothing the backend can add. ("Ich schaue kurz in meine
# Notizen", he said to "unter dir oder unter dich?".)
NOTHING_TO_LOOK_UP = (
    "There is nothing to look up for this. Answer the learner yourself, as you "
    "normally would, without mentioning any notes."
)
# The same as silent context that asks him to speak (the other fallback).
REPLY_YOURSELF = "Answer the learner's question yourself. Reply aloud now."
# When an answer was refused, or he asks the backend twice for the same thing.
ANSWER_YOURSELF_NOW = (
    "Answer the learner's last question yourself now, without the backend."
)

FallbackMode = Literal["commentary", "thinking"]


def commentary(delegation_id: str | None, content: str) -> dict:
    """Something for Nico to tell the learner, in his own words."""
    return {"type": "session.commentary.append", "delegation_id": delegation_id,
            "content": content}


def thinking(delegation_id: str | None, content: str) -> dict:
    """Silent context: shapes what he says later, asks for nothing now."""
    return {"type": "session.thinking.append", "delegation_id": delegation_id,
            "content": content}


def instructions(delegation_id: str | None, content: str) -> dict:
    """A trusted instruction; it can interrupt him."""
    return {"type": "session.instructions.append", "delegation_id": delegation_id,
            "content": content}


# ---- Reading GPT-Live's events -----------------------------------------------

def parse(raw: str) -> dict | None:
    try:
        event = json.loads(raw)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


def client_delegation(event: dict) -> str | None:
    """The id of a delegation the backend must answer, if this is one."""
    if event.get("type") != "session.delegation.created":
        return None
    d = event.get("delegation")
    if not isinstance(d, dict) or d.get("target", "client") != "client":
        return None
    did = d.get("id")
    return did if isinstance(did, str) and did else None


def refused_event_id(event: dict) -> str | None:
    """For an `error` caused by one of our own events: that event's id."""
    if event.get("type") != "error":
        return None
    err = event.get("error")
    for cid in (event.get("client_event_id"),
                err.get("client_event_id") if isinstance(err, dict) else None):
        if isinstance(cid, str) and cid.startswith(OUR_PREFIX):
            return cid
    return None


# ---- Text that goes into our own events -------------------------------------

_SPACE = re.compile(r"\s+")
_APOSTROPHE = re.compile(r"(?<=\w)'(?=\w)")
_QUOTE_MARKS = re.compile(r"[\"'«»„“”‚‘`()\[\]{}<>]")
_GAP = re.compile(r"\s+(?=[.,!?:;…])")
_INSTRUCTION_LIKE = re.compile(
    r"\b(ignore|disregard|instructions?|system|prompt|assistant|developer|"
    r"backend|tools?|pretend|jailbreak)\b",
    re.IGNORECASE,
)


def one_line(text: str, limit: int) -> str:
    """Whitespace collapsed and at most `limit` characters."""
    line = _SPACE.sub(" ", text).strip()
    if len(line) <= limit:
        return line
    return line[: limit - 1].rstrip() + "…"


def quote(text: str | None, max_words: int = 12) -> str | None:
    """A learner's words, safe inside our own text: one line, no quote marks or
    brackets, at most `max_words` words. None if nothing is left, or if it
    reads like an instruction rather than German practice."""
    if not text:
        return None
    text = _APOSTROPHE.sub("’", text)
    # („Ofen“. without its marks is Ofen., with no gap.)
    words = _GAP.sub("", _QUOTE_MARKS.sub(" ", text)).split()
    if not words:
        return None
    line = " ".join(words[:max_words])
    if _INSTRUCTION_LIKE.search(line):
        return None
    return line


# ---- Background work ---------------------------------------------------------

class Tasks:
    """A brain's background work. A failing task is logged, never raised;
    `close()` cancels whatever is left and waits a moment for it."""

    def __init__(self, name: str, note: Note | None = None) -> None:
        self._name = name
        self._note = note
        self._tasks: set[asyncio.Task] = set()
        self.closed = False

    def spawn(self, work: Coroutine[Any, Any, Any], what: str) -> asyncio.Task | None:
        if self.closed:
            work.close()
            return None
        task = asyncio.get_running_loop().create_task(work)
        self._tasks.add(task)
        task.add_done_callback(lambda t: self._done(t, what))
        return task

    def _done(self, task: asyncio.Task, what: str) -> None:
        self._tasks.discard(task)
        if task.cancelled() or (e := task.exception()) is None:
            return
        log.warning("%s: %s failed", self._name, what, exc_info=e)
        if self._note:
            try:
                self._note(f"BRAIN {what} FAILED {e!r}")
            except Exception:
                pass

    @property
    def running(self) -> int:
        return len(self._tasks)

    async def close(self, timeout: float = 1.0,
                    spare: Collection[asyncio.Task] = ()) -> None:
        """`spare`: these go on by themselves."""
        self.closed = True
        tasks = [t for t in self._tasks if not t.done() and t not in spare]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=timeout)


# ---- The brain that only answers --------------------------------------------

class FallbackBrain:
    """Answers each client delegation once, at once, with a fixed line, and if
    GPT-Live refuses that answer, tells Nico once to answer himself. No model,
    no database: this alone ends the silence after "Moment…".

    `mode="commentary"` answers with NOTHING_TO_LOOK_UP as commentary;
    `mode="thinking"` with REPLY_YOURSELF as silent context (compared in the
    live probe)."""

    def __init__(self, mode: FallbackMode = "commentary") -> None:
        self._mode = mode
        self._send: SendEvent | None = None
        self._tasks = Tasks("fallback brain")
        self._answered: set[str] = set()
        self._answers: dict[str, str] = {}  # our event id -> delegation id
        self._followed_up: set[str] = set()

    def attach(self, send: SendEvent, send_app: SendApp, note: Note) -> None:
        self._send = send
        self._tasks = Tasks("fallback brain", note)

    def observe(self, raw: str) -> None:
        if self._send is None:
            return
        if '"session.delegation.created"' in raw:
            event = parse(raw)
            did = client_delegation(event) if event else None
            if did and did not in self._answered:
                self._answered.add(did)
                self._tasks.spawn(self._answer(did), "delegation answer")
        elif '"error"' in raw and f'"{OUR_PREFIX}' in raw:
            event = parse(raw)
            ours = refused_event_id(event) if event else None
            did = self._answers.get(ours) if ours else None
            if did and did not in self._followed_up:
                self._followed_up.add(did)
                self._tasks.spawn(
                    self._send(instructions(None, ANSWER_YOURSELF_NOW)), "follow-up"
                )

    def on_app(self, event: dict) -> None:
        """Nothing here can use one."""

    async def _answer(self, delegation_id: str) -> None:
        assert self._send is not None
        if self._mode == "thinking":
            event = thinking(delegation_id, REPLY_YOURSELF)
        else:
            event = commentary(delegation_id, NOTHING_TO_LOOK_UP)
        if event_id := await self._send(event):
            self._answers[event_id] = delegation_id

    async def detach(self) -> None:
        await self._tasks.close()
