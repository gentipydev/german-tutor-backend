"""A call read from its events (app/watch/): who said what and when, what the app did
in between, and what the checks say about it.

It works the same for a call that runs and for one read from a file, and needs nothing but
the events. What the page shows is in `items`, small records with an id each: the page
keeps them by id and only needs what has changed since it last asked (`changes`)."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from app.sessions.transcript import TranscriptAssembler
from app.watch.check import Check
from app.watch.text import clip, clock, many, quoted, secs, sentences, words
from app.watch.told import Told, told

log = logging.getLogger(__name__)

# A turn that has been quiet for this long is looked at, although it may go on.
SETTLED = 2.5
ANEW = 6.0  # after a silence this long, somebody's next words are something new

LIVE_USD_PER_MINUTE = 0.05  # GPT-Live, by the second

# A phone that fell silent without a word is only missed after so long (app/live/line.py).
_MISSED_AFTER = 8.0
# Somebody who leaves the app takes its connection along: so far apart are the two.
_AT_ONCE = 3.0

_LOOKED_UP = {
    "progress": "how you are doing", "mistakes": "your mistakes", "words": "your words",
    "last_session": "your last conversation", "save_word": "saved a word for you",
    "plan_call": "set your next call", "cancel_call": "cancelled your next call",
}
_FOUND_BY = {"keywords": "by the words you used", "model": "a small model understood it",
             "repeat": "asked the same thing again"}
_HELP = {"words": "You asked for help", "say": "You asked {tutor} to say an answer",
         "pace": "You asked for another speed", "explain": "You asked for an explanation"}
_OVER = {
    "client": "You ended the call.",
    "limit": "The call reached its longest time.",
    "allowance": "This week's minutes are used up.",
    "idle": "Nobody spoke for a long time, so the app ended the call.",
    "upstream": "OpenAI ended the call.",
    "error": "The call broke off because of an error.",
    "cut": "The server was stopped during the call.",
    "gone": "Your phone did not come back.",
    "closed": "The app closed the connection, or a newer call took its place.",
}
# What the app told of itself (`phone`), as a line: its icon, its title, how bad it is.
_ON_THE_PHONE = {
    "talked over": ("tap", "You talked over {tutor}, so the app stopped the voice", "info"),
    "left": ("phone", "You left the app: {tutor} waits", "info"),
    "microphone": ("mic", "The microphone had stopped; the app opened it again", "look"),
}
# The face's reasons that have nothing to do with what is said.
_NO_REASON = ("phase:", "reset", "start")
_FACES = {"browFlash": "raised brows", "doubleBlink": "blinks twice", "tilt": "tilts the head",
          "nod": "nods", "wink": "winks", "bounce": "a little bounce"}
# In place of the level in a check's answer.
_LEVEL = {"above": "above your level", "at": "fits your level", "below": "below your level"}


@dataclass
class Turn:
    n: int
    who: str  # tutor, learner
    text: str
    at: float  # its first word came
    last: float  # its last one so far
    over: bool = False  # the other one has spoken since
    read: str = ""  # as the checks have seen it
    wait: float | None = None  # his: so long after the learner's last sound
    words: list[str] = field(default_factory=list)
    part: int = 0  # where in the text he began again after a long silence

    @property
    def sentences(self) -> list[str]:
        return sentences(self.text)

    @property
    def lately(self) -> str:
        """His words since the last long silence in this turn. After one he asks again, or
        says that the learner is back: for them that is something new."""
        return self.text[self.part:]


@dataclass
class Span:
    """A stretch in which somebody was heard."""

    at: float
    to: float | None = None  # None: they are still speaking

    def long(self, now: float) -> float:
        return (now if self.to is None else self.to) - self.at


@dataclass
class Sent:
    """Something we told the tutor."""

    n: int
    id: str | None
    t: float
    how: str  # commentary, thinking, instructions
    text: str
    what: Told
    turn: int  # the last turn before it
    to: str | None = None
    answered: bool | None = None  # GPT-Live took it, or refused it


@dataclass
class Lookup:
    id: str
    t: float
    turn: int
    answered: float | None = None  # when
    text: str = ""
    intent: str | None = None


class Story:
    def __init__(self, checks: Callable[["Story"], Sequence[Check]] | None = None) -> None:
        self.rev = 0
        self._items: dict[str, tuple[int, dict | None]] = {}
        self.t = 0.0
        self.about: dict = {}  # the `call` event
        self.state = "starting"  # starting, live, away (the phone), ending, over, refused
        self.started: float | None = None  # GPT-Live was there
        self.over_at: float | None = None
        self.reason: str | None = None
        self.hung_up = False  # the learner, before anything else ended it
        self._stopping = False  # the server was told to stop
        self.turns: list[Turn] = []
        self._transcript = TranscriptAssembler()
        self.spans: dict[str, list[Span]] = {"tutor": [], "learner": []}
        self.aways: list[Span] = []  # the phone had no connection
        self._lefts: list[float] = []  # the learner went to another app: that ends it, too
        self.sends: list[Sent] = []
        self.lookups: dict[str, Lookup] = {}
        self.prompt = ""
        self.phone_reports = False  # the app says what it does itself
        self._faces: dict[int, list[tuple[float, str, str]]] = {}
        self.billed = 0.0
        self.parted = False  # both had said goodbye (app/live/goodbye.py)
        self.usd = 0.0  # the text models
        if checks is None:
            from app.watch.choices import CHOICES
            from app.watch.working import WORKING

            self.checks: list[Check] = [c(self) for c in (*CHOICES, *WORKING)]
        else:
            self.checks = list(checks(self))
        for c in self.checks:
            c.show()
        self._head()

    # ---- The page's items ------------------------------------------------------------

    def put(self, id: str, **data: object) -> None:
        new = {"id": id, **data}
        old = self._items.get(id)
        if old is not None and old[1] == new:
            return
        self.rev += 1
        self._items[id] = (self.rev, new)

    def drop(self, id: str) -> None:
        if self._items.get(id, (0, None))[1] is not None:
            self.rev += 1
            self._items[id] = (self.rev, None)

    def changes(self, since: int = 0) -> list[dict]:
        """What is new since then. What is gone is only told to who may have seen it."""
        return [data if data is not None else {"id": id, "gone": True}
                for id, (rev, data) in self._items.items()
                if rev > since and (data is not None or since)]

    def item(self, id: str) -> dict | None:
        return self._items.get(id, (0, None))[1]

    def items_of(self, type: str) -> list[dict]:
        return [d for _, d in self._items.values() if d is not None and d["type"] == type]

    # ---- What the checks ask ------------------------------------------------------------

    @property
    def tutor(self) -> str:
        return self.about.get("tutor") or "The tutor"

    @property
    def level(self) -> str:
        return self.about.get("level") or ""

    @property
    def limit(self) -> float | None:
        return self.about.get("limit")

    @property
    def left(self) -> float | None:
        """Seconds until the call's time is up."""
        if self.limit is None or self.started is None:
            return None
        return self.limit - (self.t - self.started)

    @property
    def can(self) -> list[str]:
        return self.about.get("can") or []

    @property
    def role_play(self) -> bool:
        return self.about.get("mode") not in (None, "free")

    @property
    def is_live(self) -> bool:
        return self.state in ("live", "away")

    @property
    def turn_now(self) -> int:
        return self.turns[-1].n if self.turns else -1

    def named(self, text: str) -> str:
        return text.replace("{tutor}", self.tutor)

    def turn(self, n: int) -> Turn | None:
        return self.turns[n] if 0 <= n < len(self.turns) else None

    def turn_at(self, t: float) -> int:
        """The turn that was going on then."""
        return next((x.n for x in reversed(self.turns) if x.at <= t), -1)

    def before(self, turn: Turn, who: str) -> Turn | None:
        """The last turn of theirs before this one."""
        return next((t for t in reversed(self.turns[:turn.n]) if t.who == who), None)

    def after(self, turn: Turn, who: str) -> Turn | None:
        return next((t for t in self.turns[turn.n + 1:] if t.who == who), None)

    def span_now(self, who: str) -> Span | None:
        """What they are saying at the moment."""
        last = self.spans[who][-1] if self.spans[who] else None
        return last if last is not None and last.to is None else None

    def both(self, span: Span, who: str) -> float:
        """For how long of it the other one was heard as well."""
        end = span.at + span.long(self.t)
        return sum(max(0.0, min(end, x.at + x.long(self.t)) - max(span.at, x.at))
                   for x in self.spans[who])

    def was_away(self, start: float, end: float) -> bool:
        """Whether the phone may have been without a connection then: what was not heard or
        not answered in this time says nothing about anybody's choice."""
        return any(x.at - _MISSED_AFTER <= end and (x.to if x.to is not None else self.t) >= start
                   for x in self.aways)

    def left_app(self, t: float) -> bool:
        """Whether the learner left the app around then. (The app says so just before its
        connection goes, or once it is back.)"""
        return any(abs(t - x) < _AT_ONCE for x in self._lefts)

    def said_since(self, who: str, t: float) -> list[Turn]:
        """Their turns that have had a word since then."""
        return [x for x in self.turns if x.who == who and x.last >= t]

    def looking_up(self) -> Lookup | None:
        return next((x for x in self.lookups.values() if x.answered is None), None)

    # ---- Reading ---------------------------------------------------------------------------

    def add(self, e: dict) -> None:
        self.t = max(self.t, e["t"])
        if (read := getattr(self, f"_on_{e['k']}", None)) is not None:
            read(e)
        over = e["k"] == "result"
        if over:  # first what was said last: it may have been the goodbye
            self._settle(everything=True)
        for c in self.checks:
            self._ask(c, lambda c=c: c.on(e))
        if not over:
            self._settle()
        # (Once a second is enough; when it is over, no more seconds come.)
        if e["k"] in ("flow", "call", "openai", "voice") or self.over_at is not None:
            for c in self.checks:
                self._ask(c, c.show)
            self._head()

    def _ask(self, c: Check, do: Callable[[], None]) -> None:
        """A check that fails is left out from there on, and says so."""
        if c.broken is not None:
            return
        try:
            do()
        except Exception as e:
            log.warning("the check %s failed", c.id, exc_info=True)
            c.broken = f"This check stopped working: {type(e).__name__}: {e}"[:300]
            c.show()

    def _settle(self, everything: bool = False) -> None:
        # (Only the last few can be open.)
        for turn in self.turns[-4:]:
            if turn.read != turn.text and (
                    turn.over or everything or self.t - turn.last >= SETTLED):
                turn.read, turn.words = turn.text, words(turn.text)
                for c in self.checks:
                    self._ask(c, lambda c=c, turn=turn: c.turn(turn))

    def did(self, id: str, icon: str, title: str, *, why: str = "", text: str = "",
            state: str = "info", turn: int | None = None, t: float | None = None,
            **more: object) -> None:
        """Something the app did, for the page."""
        self.put(f"did:{id}", type="did", icon=icon, title=self.named(title),
                 why=self.named(why), text=text, state=state,
                 turn=self.turn_now if turn is None else turn,
                 t=round(self.t if t is None else t, 2), **more)

    # ---- Each kind of event --------------------------------------------------------------------

    def _on_call(self, e: dict) -> None:
        self.about = {**self.about, **{k: v for k, v in e.items() if k not in ("k", "t", "n")}}

    def _on_watch(self, e: dict) -> None:
        if e["state"] == "on":
            self.about["sound"] = bool(e.get("sound"))
        elif e["state"] == "stopping":
            self._stopping = True

    def _on_prompt(self, e: dict) -> None:
        self.prompt = str(e.get("text") or "")
        self.did("prompt", "note", "{tutor} was told who you are and how to talk with you",
                 why=many(len(self.prompt.split()), "word"), turn=-1,
                 text=f"{self.prompt}\n\nFirst turn:\n{e.get('first') or ''}")

    def _on_openai(self, e: dict) -> None:
        if e["state"] == "started":
            self.started = self.started or e["t"]
            self.state = "live"
        elif e["state"] in ("ending", "closed"):
            self._ending()

    def _ending(self) -> None:
        """Somebody hung up: what stops now stops rightly."""
        if self.is_live:
            self.state = "ending"

    def _on_refusal(self, e: dict) -> None:
        self.state, self.over_at = "refused", e["t"]
        if e.get("reason") == "play":
            self.did("refusal", "end", "The call was not started: what it was about could not "
                     "be loaded", state="info")
            return
        self.did("refusal", "end", "The call was not started: this week's minutes are used up",
                 why=f"{int(e.get('left') or 0)} s are left", state="info")

    def _on_say(self, e: dict) -> None:
        self._transcript.add(e["who"], e["d"])
        for done in self._transcript.take_completed():
            if done.seq < len(self.turns):
                self.turns[done.seq].over = True
                self._show(self.turns[done.seq])
        now = self._transcript.peek()
        if now is None:
            return
        if now.seq == len(self.turns):
            self.turns.append(Turn(now.seq, now.speaker, now.text, e["t"], e["t"]))
        turn = self.turns[now.seq]
        if e["t"] - turn.last > ANEW:
            turn.part = len(turn.text)
        turn.text, turn.last = now.text, e["t"]
        self._show(turn)

    def _show(self, turn: Turn) -> None:
        self.put(f"turn:{turn.n}", type="turn", n=turn.n, who=turn.who, text=turn.text,
                 t=round(turn.at, 2), last=round(turn.last, 2), open=not turn.over,
                 wait=None if turn.wait is None else round(turn.wait, 1))

    def answered_after(self, turn: Turn, wait: float) -> None:
        turn.wait = wait
        self._show(turn)

    def _on_voice(self, e: dict) -> None:
        spans = self.spans[e["who"]]
        if e["on"]:
            spans.append(Span(e["at"]))
        elif spans and spans[-1].to is None:
            spans[-1].to = max(e["at"], spans[-1].at)
        else:
            return
        self.put(f"voice:{e['who']}:{len(spans)}", type="voice", who=e["who"],
                 at=round(spans[-1].at, 2),
                 to=None if spans[-1].to is None else round(spans[-1].to, 2))

    def _on_ask(self, e: dict) -> None:
        if e.get("target") != "client" or not e.get("id"):
            return
        x = self.lookups[e["id"]] = Lookup(e["id"], e["t"], self.turn_now)
        self.did(f"look:{x.id}", "look", "{tutor} is looking something up …", turn=x.turn, t=x.t)

    def _on_send(self, e: dict) -> None:
        text = e.get("text") or ""
        x = Sent(e["n"], e.get("id"), e["t"], e["how"], text, told(text), self.turn_now,
                 e.get("to"))
        self.sends.append(x)
        if x.to in self.lookups:
            look = self.lookups[x.to]
            if look.answered is None:
                look.answered, look.text = e["t"], text
                self._show_lookup(look)
            return
        icon = {"thinking": "secret", "instructions": "order"}.get(x.how, "note")
        self.did(f"send:{x.n}", icon, x.what.title, why=x.what.detail, text=text)

    def _on_lookup(self, e: dict) -> None:
        look = self.lookups.get(str(e.get("id")))
        if look is not None:
            look.intent = e.get("intent")
            self._show_lookup(look, by=_FOUND_BY.get(e.get("by") or "", ""), said=e.get("said"))

    def _show_lookup(self, x: Lookup, by: str = "", said: str | None = None) -> None:
        nothing = told(x.text).kind == "nothing"
        what = _LOOKED_UP.get(x.intent or "")
        title = ("{tutor} wanted something looked up, but there was nothing to find" if nothing
                 else f"{{tutor}} {what}" if x.intent in ("save_word", "plan_call", "cancel_call")
                 else f"{{tutor}} looked up {what or 'something'}")
        after = f"answered after {secs((x.answered or self.t) - x.t)}"
        self.did(f"look:{x.id}", "look", title,
                 why="; ".join(p for p in (after, by) if p), text=x.text, turn=x.turn, t=x.t,
                 state="look" if nothing else "ok", said=said or "")

    def _on_refused(self, e: dict) -> None:
        mine = next((x for x in self.sends if x.id and x.id == e.get("id")), None)
        if mine is not None:
            mine.answered = False

    def _on_found(self, e: dict) -> None:
        """A checked sentence of the learner's (app/brain/analyzer.py)."""
        seqs = e.get("seqs") or [e["seq"]]
        turn = seqs[-1]
        if e.get("failed"):
            self.did(f"found:{e['seq']}", "check", "Your sentence could not be checked",
                     why=str(e["failed"]), state="look", turn=turn)
            return
        mistakes = e.get("mistakes") or []
        level = _LEVEL.get(e.get("level") or "", "")
        extra = [x for x in (level, f"checked in {secs(e.get('s') or 0)}") if x]
        if mistakes:
            m = mistakes[0]
            title = f"Mistake: {m['said']} → {m['correct']}"
            if len(mistakes) > 1:
                title += f" (and {len(mistakes) - 1} more)"
            extra.insert(0, "{tutor} corrected it" if m.get("fixed") else "{tutor} let it go")
        else:
            title = "Your sentence is right"
        lines = [f"{m['said']} → {m['correct']}: {m.get('about') or m.get('key')} "
                 f"({round(100 * (m.get('sure') or 0))} % sure"
                 f"{', corrected by the tutor' if m.get('fixed') else ''})" for m in mistakes]
        if e.get("right"):
            lines.append("Used right: " + "; ".join(e["right"]))
        if e.get("words"):
            lines.append("New words: " + ", ".join(e["words"]))
        if e.get("not_new"):
            lines.append("No card, you had used them yourself: " + ", ".join(e["not_new"]))
        self.did(f"found:{e['seq']}", "check", title, why=" · ".join(extra), turn=turn,
                 text="\n".join(lines), mistake=bool(mistakes))

    def _on_coach(self, e: dict) -> None:
        """Why no silent note went out after a sentence. (A note shows itself.)"""
        if e.get("silent") and (item := self.item(f"did:found:{e.get('seq')}")) is not None:
            self.put(**{**item, "silent": self.named(str(e["silent"]))})

    def _on_out(self, e: dict) -> None:
        event = e.get("event") or {}
        kind = event.get("type")
        if kind == "tutor.word":
            word = " ".join(str(x) for x in (event.get("article"), event.get("lemma")) if x)
            self.did(f"card:{word}", "card", f"Word card: {word}", why=str(event.get("gloss") or ""),
                     by=event.get("source") or "")
        elif kind == "tutor.help" and event.get("answers"):
            self.did(f"help:{e['n']}", "help", "Help shown on the phone", state="ok",
                     text="\n".join(x.get("de", "") for x in event["answers"]),
                     why=", ".join(x.get("de", "") for x in event.get("keywords") or []))
        elif kind == "tutor.call":
            at = event.get("at")
            self.did("call:next", "call", f"Next call set: {at}" if at else "Next call cancelled",
                     state="ok", why=str(event.get("question") or ""))
        elif kind == "call.end":
            self._ending()
            self.did("end", "end", "The app ended the call",
                     why=self._why_over(event.get("reason")) or str(event.get("reason")))
        elif kind == "error":
            self.did(f"error:{e['n']}", "trouble", "The phone was shown an error", state="bad",
                     why=clip(str(event.get("error") or ""), 300))

    def _on_in(self, e: dict) -> None:
        event = e.get("event") or {}
        kind = event.get("type")
        if kind == "call.help" and event.get("want") in _HELP:
            self.did(f"asked:{e['n']}", "help", _HELP[event["want"]])
        elif kind == "call.interrupt":
            self.did(f"tap:{e['n']}", "tap", "You tapped to interrupt {tutor}")
        elif kind == "session.close":
            self.hung_up = self.hung_up or self.is_live
            self._ending()
            self.did("hangup", "end", "You hung up")

    def _on_line(self, e: dict) -> None:
        if e["state"] == "broke":
            self.aways.append(Span(e["t"]))
            self.state = "away" if self.state == "live" else self.state
        elif e["state"] == "back":
            if self.aways:
                self.aways[-1].to = e["t"]
            self.state = "live" if self.state == "away" else self.state
            left = self.aways and self.left_app(self.aways[-1].at)
            self.did(f"line:{e['n']}", "phone", f"{'You are' if left else 'Your phone is'} back "
                     f"after {secs(e['away'])}",
                     state="info", why=f"{{tutor}} had said meanwhile: {quoted(e['unheard'])}"
                     if e.get("unheard") else "")

    def _on_phone(self, e: dict) -> None:
        """What the app tells of itself (its lib/live/call_reporter.dart)."""
        self.phone_reports = True
        what, data, at = e["what"], e.get("data") or {}, e["at"]
        if what == "stopped" and data.get("why") == "left":
            self._lefts.append(at)
        if what == "face" and not str(data.get("why")).startswith(_NO_REASON):
            self._face(at, str(data.get("mood")), str(data.get("why")))
        elif what == "gesture":
            name, _, why = str(data.get("what")).partition(" ← ")
            self._face(at, _FACES.get(name, name), why)
        elif what == "headphones":
            self.did(f"phone:{e['n']}", "phone", f"Headphones {'on' if data.get('on') else 'off'}",
                     turn=self.turn_at(at), t=at)
        elif line := _ON_THE_PHONE.get(str(data.get("why")) if what == "stopped" else what):
            self.did(f"phone:{e['n']}", line[0], line[1], state=line[2], turn=self.turn_at(at), t=at)

    def _face(self, at: float, what: str, why: str) -> None:
        """What the face does with the words: one line for each turn."""
        turn, start = self.turn_at(at), self.started or 0.0
        faces = self._faces.setdefault(turn, [])
        faces.append((at, what, why))
        self.did(f"face:{turn}", "face", "Face: " + ", ".join(dict.fromkeys(x for _, x, _ in faces)),
                 turn=turn, t=faces[0][0],
                 text="\n".join(f"{clock(t - start)}  {x}: {y}" for t, x, y in faces))

    def _on_taken(self, e: dict) -> None:
        for x in self.sends:
            if x.id and x.id == e.get("id"):
                x.answered = True

    def _on_usage(self, e: dict) -> None:
        if isinstance(e.get("seconds"), int | float):
            self.billed = float(e["seconds"])

    def _on_model(self, e: dict) -> None:
        self.usd += e.get("usd") or 0.0

    def _on_kept(self, e: dict) -> None:
        """What the look back on the call leaves behind (app/brain/review.py)."""
        level, back = e.get("level"), e.get("taken_back") or []
        why = [f"you spoke at about {level}" if level and level != "unclear" else "",
               f"{len(back)} of {many(e.get('found') or 0, 'mistake')} taken back" if back else ""]
        lines = [f"Notes for the next call: {e.get('notes') or '–'}",
                 f"In your notebook: {': '.join(filter(None, (e.get('title'), e.get('recap')))) or '–'}",
                 *(f"To say again: {x}" for x in e.get("say_again") or []),
                 *(f"No mistake after all: {x}" for x in back)]
        self.did("kept", "note", "What {tutor} keeps of this call", state="ok",
                 why=" · ".join(x for x in why if x), text="\n".join(lines))

    def _on_result(self, e: dict) -> None:
        if self.state != "refused":
            self.reason = self._who_ended(e.get("reason"))
            self.state = "over"
        self.over_at = e["t"]
        for who, spans in self.spans.items():
            if spans and spans[-1].to is None:
                self._on_voice({"who": who, "on": False, "at": e["t"]})
        for turn in self.turns[-1:]:
            turn.over = True
            self._show(turn)

    def _on_parted(self, e: dict) -> None:
        self.parted = True

    def _why_over(self, reason: str | None) -> str:
        if self.parted and reason in ("idle", "limit", "allowance"):
            return "You had both said goodbye, so the app ended the call."
        return _OVER.get(reason or "", "")

    def _who_ended(self, reason: str | None) -> str | None:
        """For the relay "client" is all that ends on the phone's side of it."""
        if self.hung_up:  # (GPT-Live closes its side as well then, and may be first.)
            return "client"
        if reason != "client":
            return reason
        return "cut" if self._stopping else "gone" if self.state == "away" else "closed"

    # ---- The line at the top ------------------------------------------------------------------

    def _head(self) -> None:
        look = sum(len([m for m in c.marks.values() if m["level"] == "look"]) for c in self.checks)
        bad = sum(len([m for m in c.marks.values() if m["level"] == "bad"]) for c in self.checks)
        since = self.started if self.started is not None else 0.0
        long = max(0.0, (self.over_at if self.over_at is not None else self.t) - since)
        left = self.state == "away" and self.left_app(self.aways[-1].at)
        self.put("call", type="call", state=self.state, left=left, tutor=self.about.get("tutor"),
                 learner=self.about.get("learner"), level=self.level,
                 mode=self.about.get("mode"), topic=self.about.get("topic"),
                 began=self.about.get("began"), server=self.about.get("server"),
                 limit=self.limit, long=round(long), start=round(since, 2), now=round(self.t, 1),
                 billed=round(self.billed),
                 usd=round(max(self.billed, long if self.started else 0.0) / 60
                           * LIVE_USD_PER_MINUTE + self.usd, 3),
                 look=look, bad=bad, broken=sum(c.broken is not None for c in self.checks),
                 sound=bool(self.about.get("sound")),
                 good=sum(len(c.good) for c in self.checks), turns=len(self.turns),
                 why=self._why_over(self.reason))
