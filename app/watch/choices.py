"""Was that the right choice? What the tutor and the app decide in a call, by rules.

Each rule is one the tutor has in his instructions (app/tutor/persona.py) or that the
app's own code follows (the guard, the coach, the desk). The limits are measured on 22
recorded calls (2026-12-25), so that an ordinary good conversation shows no marks.

"bad" is for what is surely wrong, "look" for what a person should judge."""

import re

from app.brain.coach import says_too_easy
from app.brain.next_call import offers_a_call
from app.brain.reminder import is_leaving
from app.live.goodbye import GOODBYE, Parting
from app.watch.check import Check, PhoneCheck
from app.watch.story import Lookup, Sent, Span, Turn
from app.watch.text import (
    clip,
    clock,
    many,
    middle,
    quoted,
    secs,
    sentences,
    shared_run,
    unquoted,
    words,
)

TALK, TEACH, RULES, OPINION = "talk", "teach", "rules", "opinion"

SURE = 0.8  # a mistake, as the analyzer uses the word
LIKELY = 0.75  # enough to look at it when such a sentence was praised

_PRAISE = re.compile(
    r"^\W*(?:ja\W+|oh\W+|schön\W+)?(?:sehr (?:gut|schön)|genau|perfekt|super|klasse|richtig|prima|"
    r"toll|wunderbar|das (?:ist|war) (?:sehr )?(?:gut|richtig|perfekt|klar))\b|"
    r"\b(?:dein|ihr|der) satz (?:ist|war) (?:(?:auch|sehr|schon|ganz) )*(?:gut|richtig|perfekt)\b",
    re.IGNORECASE)
_CORRECTS = re.compile(
    r"\bfast(?:[!.:]| richtig| perfekt)|\bnicht ganz\b|\brichtig (?:heißt|wäre)|\bman sagt\b|"
    r"\bbesser(?::| wäre)|\bkleine[rn]? (?:korrektur|fehler|punkt)", re.IGNORECASE)
_LOOKS_IN_NOTES = re.compile(
    r"\b(?:schau\w*|seh\w*|guck\w*)\b[^.!?]{0,30}\b(?:notizen|nach)\b|"
    r"\b(?:look|check)\w*\b[^.!?]{0,20}\bnotes\b", re.IGNORECASE)
_REMEMBERS = re.compile(
    r"\bdu hast (?:es|das|mir|mir das|es mir|das mir)\b[^.!?]{0,30}\b(?:gesagt|erzählt)\b|"
    r"\bich (?:erinnere mich|weiß (?:das |es )?noch(?! nicht))\b", re.IGNORECASE)
_LAST_TIME = re.compile(
    r"\b(?:(?:beim )?letzte[nrs]? (?:mal|gespräch|stunde)|last time)\b", re.IGNORECASE)
_PROMISES = re.compile(
    r"\bjeden tag\b[^.!?]{0,60}\bfür dich\b|"
    r"\bich (?:schicke?|bereite|mache|erstelle|erinnere) (?:dir|dich|dir das|es dir)\b"
    r"[^.!?]{0,60}\b(?:vor|bis|morgen|jeden|nachricht|übung\w*|plan|liste)\b", re.IGNORECASE)
_STAYS = re.compile(r"\bnicht (?:tschüss|gehen|los|weg)\b", re.IGNORECASE)
_TIME = re.compile(r"\b(?:zeit|minuten?|time)\b", re.IGNORECASE)
_ONCE_MORE = re.compile(
    r"\b(?:noch ?(?:ein)?mal|wie bitte|wiederhol\w*|langsam\w*|again|repeat|was hast du gesagt|"
    r"nicht verstanden|verstehe (?:das |dich )?nicht)\b", re.IGNORECASE)
_AGAIN = re.compile(r"\bnoch ?(?:ein)?mal\b|\bonce more\b|\bagain\b", re.IGNORECASE)
_ARE_YOU_THERE = re.compile(
    r"\bhallo\b|\bhörst du\b|\bmich (?:noch )?hören\b|\b(?:bist|sind) (?:du|sie) (?:noch )?da\b|"
    r"\bhello\b|\bare you (?:still )?there\b|\bcan you hear\b", re.IGNORECASE)
_TELL_ME = re.compile(
    r"\b(?:erzähle?|erkläre?|erzählen sie|erklären sie) (?:mir|uns|bitte|doch|mal|etwas|das)\b|"
    r"\bkannst du\b[^.!?]{0,30}\b(?:erzählen|erklären)\b|\btell me\b", re.IGNORECASE)
_EXAM = re.compile(
    r"\bprüfung|\bexam(?:en)?\b|\b(?:dtz|goethe|telc|testdaf|ösd|dsh)\b|\bzertifikat", re.IGNORECASE)
_ASKS = re.compile(
    r"\?|\b(?:warum|wieso|weshalb|was (?:ist|bedeutet|heißt|macht|denkst|für)|wie (?:heißt|sagt|lange?|"
    r"viel\w*|geht|gut)|kannst du|hast du|weißt du|what|how|why)\b", re.IGNORECASE)
_LATIN = re.compile(r"[a-zäöüßëçéèêáàâíìîóòôúùûñ]", re.IGNORECASE)
# Words that say nothing about what was told.
_COMMON = set("""gesagt erzählt schon nicht einmal mehr wieder habe haben hatte kann kannst wohne
wohnen arbeite arbeiten spreche sprechen immer heute gestern morgen etwas deutsch dieser diese
dieses meine meinen deine deinen unser unsere vielleicht eigentlich natürlich genau stimmt danke
bitte über unter zwischen welche welcher dann damit weil dass wenn oder aber""".split())


# ---- Taking turns ---------------------------------------------------------------------

class Opens(Check):
    id, group, title = "opens", TALK, "{tutor} starts the conversation"
    about = "The first sound must come within 4 seconds."

    def on(self, e: dict) -> None:
        s = self.s
        if s.started is None or 0 in self.good or 0 in self.marks and s.spans["tutor"] == []:
            return
        if s.spans["tutor"]:
            self.wait = s.spans["tutor"][0].at - s.started
            if self.wait <= 4.0:
                self.fine(0)
            elif 0 not in self.marks or self.marks[0]["level"] == "bad":
                self.mark(0, "look", f"{{tutor}} only started after {secs(self.wait)}", turn=0)
        elif s.is_live and s.t - s.started > 8.0:
            self.mark(0, "bad", "{tutor} says nothing", "Nothing was heard for 8 s.", turn=-1)

    def says(self) -> str:
        return f"after {secs(self.wait)}" if self.s.spans["tutor"] and hasattr(self, "wait") else ""


class Replies(Check):
    """From the learner's last sound to his first. When they go on speaking, it was a pause
    to think, and he was right to wait, unless they ask whether he is there at all."""

    id, group, title = "replies", TALK, "Answers in good time"
    about = ("From your last sound to {tutor}'s first. Beginners get longer to think, so up to 4 s "
             "is normal, with a lookup 6 s.")
    FAST, WITH_LOOKUP, LATE = 4.0, 6.0, 8.0

    def __init__(self, story) -> None:
        super().__init__(story)
        self.waits: list[float] = []
        self.pauses = 0
        self._since: tuple[int, float] | None = None  # which of their stretches, its end
        # They speak again after a long silence of his: which stretch, its end, when they
        # went on, and how much they had said by then (their words come a moment later).
        self._left: tuple[int, float, float, int] | None = None

    def on(self, e: dict) -> None:
        if e["k"] == "voice":
            if e["who"] == "tutor":
                if e["on"]:
                    self._answered(e["at"])
            elif e["on"]:
                if self._since is not None:
                    self._goes_on(e["at"])
                self._since = None
            else:
                self._stopped(e["at"])
        elif e["k"] == "say" and e["who"] == "learner" and self._left is not None:
            key, end, at, had = self._left
            if _ARE_YOU_THERE.search(self._all_theirs()[had:]):
                self._left = None
                self.waits.append(at - end)
                self.pauses -= 1
                self.mark(key, "bad", f"{{tutor}} did not answer for {int(at - end)} s",
                          "You had to ask whether {tutor} is there.")
            elif self.s.t - at > self.LATE:
                self._left = None
        elif e["k"] == "flow" and self._since is not None and self.s.state == "live":
            key, end = self._since
            waited = self.s.t - end
            if waited > self.LATE and self._spoke(key) and not self._said_goodbye():
                self.mark(key, "look", f"{{tutor}} has not answered for {int(waited)} s",
                          "Or {tutor} is waiting because your sentence did not sound finished.")

    def _spoke(self, key: int) -> bool:
        return bool(self.s.said_since("learner", self.s.spans["learner"][key].at))

    def _said_goodbye(self) -> bool:
        """Both have: nobody owes an answer any more."""
        return len(self.s.turns) > 1 and all(
            GOODBYE.search(t.text) is not None for t in self.s.turns[-2:])

    def _goes_on(self, at: float) -> None:
        """They speak again, and he has said nothing yet: a pause to think, however long. If it
        was no pause, their next words say so."""
        key, end = self._since
        self.forget(key)
        self.pauses += 1
        if at - end > self.LATE and self._spoke(key) and not self.s.was_away(end, at):
            self._left = key, end, at, len(self._all_theirs())

    def _all_theirs(self) -> str:
        return " ".join(t.text for t in self.s.turns if t.who == "learner")

    def _stopped(self, end: float) -> None:
        self._since = len(self.s.spans["learner"]) - 1, end
        # That they have stopped is known a moment later: he may have begun already.
        began = [x.at for x in self.s.spans["tutor"] if x.at >= end - 0.4]
        if began:
            self._answered(began[0])

    def _answered(self, at: float) -> None:
        if self._since is None:
            return
        key, end = self._since
        self._since = None
        wait = max(0.0, at - end)
        if not self._spoke(key) or self.s.was_away(end, at):
            return
        turn = self.s.turns[-1]
        if turn.who == "tutor":
            self.s.answered_after(turn, wait)
        self.waits.append(wait)
        looked = any(x.t >= end - 1.0 for x in self.s.lookups.values())
        if wait <= (self.WITH_LOOKUP if looked else self.FAST):
            self.fine(key)
        else:
            self.mark(key, "bad" if wait > self.LATE else "look",
                      f"{{tutor}} answered only after {secs(wait)}",
                      "Something was looked up meanwhile." if looked else "", turn=turn.n)

    def says(self) -> str:
        if not self.waits:
            return ""
        text = f"usually {secs(middle(self.waits))}, at most {secs(max(self.waits))}"
        return text + (f"; waited through {many(self.pauses, 'pause')}" if self.pauses else "")


class LetsFinish(Check):
    id, group, title = "finish", TALK, "Lets you finish"
    about = "Marked when {tutor} speaks for more than half a second while you are still speaking."
    OVER = 0.5

    def __init__(self, story) -> None:
        super().__init__(story)
        self.of = 0

    def on(self, e: dict) -> None:
        if e["k"] != "voice" or e["who"] != "learner" or e["on"]:
            return
        key = len(self.s.spans["learner"]) - 1
        mine = self.s.spans["learner"][key]
        if not self.s.said_since("learner", mine.at):
            return
        self.of += 1
        for his in self.s.spans["tutor"]:
            over = min(mine.to, his.at + his.long(self.s.t)) - his.at
            if his.at > mine.at + 0.3 and over > self.OVER:
                self.mark(key, "bad" if over > 1.5 else "look",
                          "{tutor} started to speak while you were still speaking",
                          f"Both of you spoke for {secs(over)}.")
                return
        self.fine(key)

    def says(self) -> str:
        return f"{len(self.good)} of {many(self.of, 'time')}" if self.of else ""


class Stops(Check):
    id, group, title = "stops", TALK, "Stops when you interrupt"
    about = ("{tutor} must be quiet 2 seconds after you start to speak, or after you tap, and stay "
             "quiet. What counts is what your phone played, if it says so.")
    TAP = 6.0  # so long it is watched after a tap
    BACK, AGAIN = 4.0, 0.7  # heard again so soon, for longer than a "Ja?"

    def __init__(self, story) -> None:
        super().__init__(story)
        self._cut: list[tuple[int, Span, Span]] = []
        self._taps: list[tuple[str, float]] = []
        self._hushed: list[float] = []  # the app stopped the voice when they talked over it
        self._tap: float | None = None  # it stopped the voice for a tap then
        self._back: float | None = None  # and the voice was heard again then

    def on(self, e: dict) -> None:
        if e["k"] == "phone":
            self._phone(e["what"], e.get("data") or {}, e["at"])
        if (e["k"] == "in" and (e.get("event") or {}).get("type") == "call.interrupt"
                and not self.s.phone_reports):
            self._taps.append((f"tap{e['n']}", e["t"]))
        if e["k"] == "voice" and e["who"] == "learner" and e["on"]:
            his = self.s.span_now("tutor")
            if his is not None and his.at < e["at"] - 0.3:
                spans = self.s.spans["learner"]
                self._cut.append((len(spans) - 1, spans[-1], his))
        if e["k"] not in ("voice", "flow"):
            return
        for tap in list(self._taps):
            self._tapped(*tap)
        for cut in list(self._cut):
            key, mine, his = cut
            if mine.to is None or (his.to is None and self.s.t - mine.at < 4.5):
                continue
            self._cut.remove(cut)
            said = [t for t in self.s.said_since("learner", mine.at) if t.at <= mine.to + 2.5]
            if mine.long(self.s.t) < 0.6 or sum(len(words(t.text)) for t in said) < 2:
                continue  # a cough, or "ja": no reason to stop
            on = (his.to if his.to is not None else self.s.t) - mine.at
            # (What OpenAI goes on sending is not heard any more once the app has stopped it.)
            if on <= 2.0 or any(-0.5 <= x - mine.at <= 2.0 for x in self._hushed):
                self.fine(key)
            else:
                self.mark(key, "bad" if on > 4.0 else "look",
                          f"{{tutor}} went on for {secs(on)} after you started to speak",
                          turn=said[-1].n)

    def _phone(self, what: str, data: dict, at: float) -> None:
        """The app stops the voice itself. OpenAI may go on for seconds, and that must not be
        heard: the learner has been told that it is their turn."""
        tap = self._tap
        if what == "stopped":
            if data.get("why") == "talked over":
                self._hushed.append(at)
            self._tap, self._back = at if data.get("why") == "tap" else None, None
        elif tap is None:
            return
        elif what == "heard" and self._back is None and tap < at <= tap + self.BACK:
            if any(tap < x.at < at for x in self.s.spans["learner"]):
                self._tap = None  # that is the answer
                self.fine(f"tap{tap}")
            else:
                self._back = at
        elif what == "quiet" and self._back is not None:
            long = float(data.get("ms") or 0) / 1000
            if long >= self.AGAIN:
                self.mark(f"tap{tap}", "bad" if long >= 2.0 else "look",
                          "You tapped, and then {tutor} was heard again",
                          f"{secs(self._back - tap)} after the tap, for {secs(long)}.",
                          turn=self.s.turn_at(self._back), t=self._back)
            else:
                self.fine(f"tap{tap}")
            self._tap = self._back = None
        elif self._back is None and at > tap + self.BACK:
            self._tap = None
            self.fine(f"tap{tap}")

    def _tapped(self, key: str, at: float) -> None:
        mine = next((x.at for x in self.s.spans["learner"] if x.at > at), None)
        end = min(at + self.TAP, self.s.t if mine is None else mine)
        if mine is None and self.s.t < at + self.TAP:
            return
        self._taps.remove((key, at))
        on = self.s.both(Span(at + 2.0, end), "tutor") if end > at + 2.0 else 0.0
        if on <= 1.5:  # (or a short "Ja?")
            self.fine(key)
        else:
            self.mark(key, "bad" if on > 3.0 else "look",
                      "{tutor} went on speaking after you tapped", turn=self.s.turn_at(at), t=at)

    def says(self) -> str:
        return many(len(self.good) + len(self.marks), "interruption") if self.good else ""


class GivesTime(Check):
    id, group, title = "time", TALK, "Gives you time to think"
    about = ("After {tutor}'s turn it is yours, however long you think. Marked when {tutor} goes "
             "on after 3 quiet seconds without being asked to.")
    QUIET = 3.0

    def on(self, e: dict) -> None:
        if e["k"] != "voice" or e["who"] != "tutor" or not e["on"]:
            return
        his, s = self.s.spans["tutor"], self.s
        if len(his) < 2 or his[-2].to is None:
            return
        end, at = his[-2].to, his[-1].at
        if any((x.to or s.t) > end - 0.5 for x in s.spans["learner"]) or s.said_since(
                "learner", end - 0.5):
            return  # they have spoken since
        if at - end < self.QUIET or s.was_away(end, at):
            return
        asked = next((x for x in reversed(s.sends) if x.how != "thinking" or x.what.kind in (
            "wind_down", "offer_call", "scene_ends")), None)
        if asked is not None and at - asked.t < 10.0:
            return
        self.mark(len(his), "look", f"{{tutor}} went on after {secs(at - end)} of silence",
                  "It was your turn, and nothing had asked {tutor} to speak.")

    def turn(self, turn: Turn) -> None:
        if turn.who == "learner":
            self.good.add(turn.n)

    def says(self) -> str:
        return "waits for you" if not self.marks else ""


class TurnSign(PhoneCheck):
    """The page has to guess whose turn it is: the tutor's voice is one stream, pauses included."""

    id, group, title = "sign", TALK, "The page shows whose turn it is"
    about = ("Marked when it says “your turn” and {tutor} goes on speaking, when it says so only "
             "2.5 seconds after {tutor}'s last word, and when it is wrong for more than a second.")
    SOON, LATE, WRONG = 3.0, 2.5, 1.2

    def __init__(self, story) -> None:
        super().__init__(story)
        self._signs: list[tuple[float, str]] = []
        self._speaks = False  # the tutor is heard, on the phone
        self._ended: float | None = None  # the last sound of it
        self._stopped = -9.0
        self._yours: tuple[int, float] | None = None  # “your turn”, and nobody has spoken since
        self._of = 0

    def on(self, e: dict) -> None:
        super().on(e)
        if e["k"] == "voice" and e["who"] == "learner" and e["on"]:
            self._right()

    def _right(self) -> None:
        if self._yours is not None and self._yours[0] not in self.marks:
            self.good.add(self._yours[0])
        self._yours = None

    def phone(self, what: str, data: dict, at: float) -> None:
        if what == "turn":
            self._sign(str(data.get("whose")), at)
        elif what == "heard":
            self._speaks = True
            self._goes_on(at)
        elif what == "quiet":  # told half a second later: the sign may be here already
            self._speaks, self._ended = False, at
            self._was_shown(at - float(data.get("ms") or 0) / 1000, at)
            self._soon()
        elif what == "stopped":  # it is the learner's turn at once
            self._speaks, self._ended, self._stopped = False, None, at
        elif what == "beat" and self._yours is not None and at - self._yours[1] > self.SOON:
            self._right()

    def _sign(self, whose: str, at: float) -> None:
        before = self._signs[-1][1] if self._signs else ""
        self._signs.append((at, whose))
        if whose == "tutor":  # (a short gap in the voice is no "heard" of its own)
            self._goes_on(at)
        if whose != "learner" or before != "tutor":
            return
        self._of += 1
        if at - self._stopped < 1.0:  # not a guess: the learner has stopped the tutor
            self.good.add(self._of)
            return
        self._yours = self._of, at
        self._soon()

    def _soon(self) -> None:
        if self._yours is None or self._speaks or self._ended is None:
            return
        n, since = self._yours
        if since - self._ended > self.LATE and not self._learner(self._ended, since):
            self.then(n, "look", f"“Your turn” came only {secs(since - self._ended)} after "
                      "{tutor}'s last word", at=since)

    def _goes_on(self, at: float) -> None:
        if self._yours is None:
            return
        n, since = self._yours
        self._yours = None
        if at - since < self.SOON and not self._learner(since, at):
            self.then(n, "look", "“Your turn” came too early",
                      f"{{tutor}} went on speaking {secs(max(0.1, at - since))} later.", at=since)
        elif n not in self.marks:
            self.good.add(n)

    def _was_shown(self, start: float, end: float) -> None:
        """What the page said while the tutor was heard."""
        if not self._signs:
            return
        wrong = 0.0
        for (at, whose), after in zip(self._signs, [*self._signs[1:], (end, "")], strict=True):
            a, b = max(at, start), min(after[0], end)
            if whose != "tutor" and b > a:
                wrong += b - a - self._learner(a, b)
        if wrong > self.WRONG:
            self.then(f"wrong{end}", "look", f"{{tutor}} was speaking, but the page did not "
                      f"show it for {secs(wrong)}", at=start)

    def _learner(self, start: float, end: float) -> float:
        return self.s.both(Span(start, end), "learner")

    def says(self) -> str:
        return f"{len(self.good)} of {many(self._of, 'time')}" if self._of else ""


class Hears(Check):
    id, group, title = "hears", TALK, "Understands your words"
    about = "Marked when you speak for more than a second and no words arrive within 5 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._open: dict[int, Span] = {}

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] == "voice" and e["who"] == "learner" and not e["on"]:
            span = s.spans["learner"][-1]
            if span.long(s.t) >= 1.2:
                self._open[len(s.spans["learner"]) - 1] = span
        if e["k"] not in ("flow", "result"):
            return
        for key, span in list(self._open.items()):
            if s.said_since("learner", span.at):
                self.fine(key)
            elif s.t - span.to < 5.0:
                continue
            elif not s.both(span, "tutor") and not s.was_away(span.at, s.t):
                self.mark(key, "look", f"You spoke for {secs(span.long(s.t))}, but no words arrived",
                          "It may have been a noise. If you said something, {tutor} did not get it.",
                          t=span.at)
            del self._open[key]

    def turn(self, turn: Turn) -> None:
        letters = [c for c in turn.text if c.isalpha()]
        if turn.who == "learner" and len(letters) >= 4 and (
                sum(bool(_LATIN.match(c)) for c in letters) < 0.6 * len(letters)):
            self.mark(f"script{turn.n}", "look", "Your words were taken for another language",
                      quoted(turn.text), turn=turn.n)

    def says(self) -> str:
        return f"{len(self.good)} of {many(len(self.good) + len(self.marks), 'time')}" if (
            self.good) else ""


class NoEcho(Check):
    id, group, title = "echo", TALK, "Does not hear itself"
    about = "Marked when “your” words are {tutor}'s own, picked up by the microphone."

    def turn(self, turn: Turn) -> None:
        if turn.who != "learner" or len(turn.words) < 3:
            return
        s = self.s
        # Only what he had said before: what he says after them, he repeats from them.
        heard = " ".join(t.text for t in s.turns[max(0, turn.n - 3):turn.n] if t.who == "tutor")
        run = shared_run(turn.words, words(heard))
        # And only while he was heard: "Sag mal: …" is there to be said again.
        mine = next((x for x in reversed(s.spans["learner"]) if x.at <= turn.last), None)
        together = mine is not None and s.both(mine, "tutor") > 0.6 * mine.long(s.t)
        if together and run >= 4 and run >= 0.7 * len(turn.words):
            self.mark(turn.n, "bad", "The microphone picked up {tutor}'s own voice",
                      f"{quoted(turn.text)} was taken for yours.", turn=turn.n)
        else:
            self.fine(turn.n)

    def says(self) -> str:
        return "no echo" if self.good and not self.marks else ""


class LetsTalk(Check):
    id, group, title = "share", TALK, "Lets you talk"
    about = ("How much of the talking is yours: a quarter is usual for a beginner. Marked below "
             "15 %, from the third minute on.")

    def __init__(self, story) -> None:
        super().__init__(story)
        self.share: float | None = None

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] not in ("flow", "result") or s.started is None:
            return
        his, yours = (sum(x.long(s.t) for x in s.spans[w]) for w in ("tutor", "learner"))
        if his + yours < 20:
            return
        self.share = yours / (his + yours)
        if s.t - s.started < 150:
            return
        if self.share < 0.15:
            self.mark(0, "look", f"You speak only {round(100 * self.share)} % of the time",
                      f"{{tutor}} {clock(his)} min, you {clock(yours)} min.")
        else:
            self.fine(0)

    def says(self) -> str:
        return "" if self.share is None else f"{round(100 * self.share)} % of the talking is yours"


# ---- Teaching ----------------------------------------------------------------------------

class Short(Check):
    id, group, title = "short", TEACH, "Keeps it short"
    about = ("One or two sentences, then you. Marked from about 35 words on (45 when you had "
             "asked something, 70 when you wanted to be told more, more from B1 on).")
    MOST = {"A0": 28, "A1": 34, "A2": 36, "B1": 45, "B2": 55, "C1": 65, "C2": 65}

    def __init__(self, story) -> None:
        super().__init__(story)
        self.long: dict[tuple[int, int], int] = {}

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        key = turn.n, turn.part
        n = self.long[key] = len(words(turn.lately))
        asked = self.s.before(turn, "learner")
        most = self.MOST.get(self.s.level, 40)
        if asked is not None and _TELL_ME.search(asked.text):
            most *= 2  # they wanted a story
        elif asked is not None and _ASKS.search(asked.text):
            most = round(most * 1.35)
        if n > most:
            self.mark(key, "look", f"A long turn: {many(n, 'word')}",
                      f"{len(sentences(turn.lately))} sentences. {{tutor}} should say one or two.",
                      turn=turn.n)
        else:
            self.fine(key)

    def says(self) -> str:
        real = [n for n in self.long.values() if n > 2]
        return f"usually {many(round(middle(real)), 'word')}, at most {max(real)}" if real else ""


class OneQuestion(Check):
    id, group, title = "question", TEACH, "One question at a time"
    about = "Marked from three questions in one turn on."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.two: set[tuple[int, int]] = set()

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        key = turn.n, turn.part
        n = sum(x.endswith("?") for x in sentences(turn.lately))
        self.two.discard(key)
        if n >= 3:
            self.mark(key, "look", f"{n} questions in one turn", turn=turn.n)
        elif n:
            self.fine(key)
            if n == 2:
                self.two.add(key)

    def says(self) -> str:
        return f"two at once: {many(len(self.two), 'time')}" if self.two else (
            "always one" if self.good else "")


class Mistakes(Check):
    id, group, title = "mistakes", TEACH, "Notices your mistakes"
    about = ("Every sentence of yours is checked by a small model. {tutor} may let small slips go, "
             "but must not praise a wrong sentence. (What the recognition wrote down is what is "
             "checked: it sometimes repairs a mistake.)")

    def __init__(self, story) -> None:
        super().__init__(story)
        self.fixed = self.let_go = 0

    def on(self, e: dict) -> None:
        if e["k"] != "found":
            return
        turn = self.s.turn((e.get("seqs") or [e.get("seq", -1)])[-1])
        reply = self.s.after(turn, "tutor") if turn is not None else None
        for i, m in enumerate(e.get("mistakes") or []):
            sure = m.get("sure") or 0
            if sure < LIKELY or reply is None:
                continue
            key = f"{e['seq']}.{i}"
            aloud = words(m["correct"])
            said_right = shared_run(aloud, words(reply.text)) >= max(1, len(aloud) - 1)
            if m.get("fixed") or said_right:
                self.fixed += 1
                self.fine(key)
            elif (praise := _PRAISE.search(reply.text)) is not None:
                self.mark(key, "look", "Praised a sentence with a mistake",
                          f"You said {quoted(m['said'])} (right: {quoted(m['correct'])}), and "
                          f"{{tutor}} answered “{praise.group().strip()}”.", turn=turn.n)
            elif sure >= SURE:
                self.let_go += 1
                self.fine(key)

    def says(self) -> str:
        parts = [f"{self.fixed} corrected"] if self.fixed else []
        parts += [f"{self.let_go} let go"] if self.let_go else []
        return ", ".join(parts)


class RightIsRight(Check):
    id, group, title = "right", TEACH, "Does not correct what is right"
    about = "Marked when {tutor} says “Fast!” or “Besser:” to a sentence without a mistake."

    def on(self, e: dict) -> None:
        if e["k"] != "found" or e.get("failed") or e.get("mistakes") or e.get("doubt"):
            return
        turn = self.s.turn((e.get("seqs") or [e["seq"]])[-1])
        reply = self.s.after(turn, "tutor") if turn is not None else None
        if reply is None:
            return
        cue = _CORRECTS.search(reply.text)
        if cue is not None:
            self.mark(turn.n, "look", "Corrected a sentence that seems right",
                      f"You said {quoted(turn.text)}; {{tutor}}: {quoted(reply.text[cue.start():])}",
                      turn=turn.n)
        else:
            self.fine(turn.n)

    def says(self) -> str:
        return many(len(self.good), "right sentence") if self.good else ""


class Level(Check):
    """When it is too easy or too hard for the learner, he has to be told."""

    id, group, title = "level", TEACH, "Adapts to your level"
    about = ("When you say it is too easy, or answer above (or below) your level three times, "
             "{tutor} must be told within 90 seconds.")
    WITHIN = 90.0

    def __init__(self, story) -> None:
        super().__init__(story)
        self.heard: list[str] = []
        self._due: dict[str, tuple[float, int, str]] = {}  # way -> when, the turn, why

    def turn(self, turn: Turn) -> None:
        if turn.who == "learner" and says_too_easy(turn.text):
            self._need("up", turn.n, f"You said {quoted(turn.text)}")

    def _need(self, way: str, turn: int, why: str) -> None:
        told = any(x.what.kind == f"level_{way}" for x in self.s.sends)
        known = way in self._due or way in self.good or way in self.marks
        if not told and not known and not self.s.role_play:
            self._due[way] = self.s.t, turn, why

    def on(self, e: dict) -> None:
        if e["k"] == "found" and e.get("level") in ("above", "at", "below"):
            self.heard.append(e["level"])
            last = self.heard[-6:]
            for word, other, way in (("above", "below", "up"), ("below", "above", "down")):
                if last.count(word) >= 3 and other not in last:
                    self._need(way, (e.get("seqs") or [e["seq"]])[-1],
                               f"{last.count(word)} of your last {len(last)} answers were "
                               f"{word} your level")
        for x in self.s.sends[-1:]:
            if (way := x.what.kind.removeprefix("level_")) in ("up", "down"):
                self._due.pop(way, None)
                self.fine(way)
        for way, (since, turn, why) in list(self._due.items()):
            if self.s.t - since > self.WITHIN:
                del self._due[way]
                self.mark(way, "bad", "{tutor} was never told that this is too "
                          + ("easy for you" if way == "up" else "hard for you"),
                          f"{why}, and nothing changed for {int(self.WITHIN)} s.", turn=turn)

    def says(self) -> str:
        if not self.heard:
            return ""
        parts = [f"{self.heard.count(w)} {w}" for w in ("above", "at", "below")
                 if self.heard.count(w)]
        return f"your answers against {self.s.level or 'your level'}: {', '.join(parts)}"

    @property
    def state(self) -> str:
        found = super().state
        return "ok" if found == "open" and self.heard else found


class Keeps(Check):
    """After the call: whether the choices in it fit what the larger model says, which has
    read all of it."""

    id, group, title = "kept", TEACH, "Looks back rightly"
    about = ("After the call a larger model reads all of it. Marked when it hears another level than "
             "the one set in the app, or takes back a third of the mistakes that were found.")
    ORDER = ("A0", "A1", "A2", "B1", "B2", "C1", "C2")

    def __init__(self, story) -> None:
        super().__init__(story)
        self._says = ""

    def on(self, e: dict) -> None:
        if e["k"] == "review" and e["state"] in ("skipped", "none", "taken", "stopped", "failed"):
            self.unused = "The call was not looked over"
        if e["k"] != "kept":
            return
        level, set_to = e.get("level"), self.s.level
        found, back = e.get("found") or 0, e.get("taken_back") or []
        self._says = f"{found - len(back)} of {many(found, 'mistake')} kept" if found else ""
        if level in self.ORDER and set_to in self.ORDER:
            self._says = "; ".join(x for x in (f"you spoke at about {level}", self._says) if x)
            if abs(self.ORDER.index(level) - self.ORDER.index(set_to)) > 1:
                self.mark("level", "look",
                          f"You spoke at about {level}, but the app is set to {set_to}",
                          "You can change it in the settings, under “Stufe”.")
        if len(back) >= 2 and len(back) * 3 >= found:
            self.mark("back", "look", f"{len(back)} of {found} mistakes were none after all",
                      "; ".join(back))
        self.good.add(0)

    def says(self) -> str:
        return self._says or ("" if self.good else "after the call")


class NoRepeats(Check):
    id, group, title = "repeats", TEACH, "Does not repeat itself"
    about = "Marked when {tutor} says the same sentence again and you had not asked for it."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._said: dict[str, int] = {}

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        asked = self.s.before(turn, "learner")
        meant = (asked is not None and _ONCE_MORE.search(asked.text)) or _AGAIN.search(
            turn.text) or any(
            x.what.kind in ("back", "say", "slower", "explain", "interrupted", "easier")
            and turn.at - 12 < x.t < turn.last for x in self.s.sends)
        for sentence in sentences(unquoted(turn.text)):
            said = words(sentence)
            if len(said) < 4 or _LOOKS_IN_NOTES.search(sentence):
                continue
            first = self._said.setdefault(" ".join(said), turn.n)
            if first != turn.n and not meant:
                self.mark(turn.n, "look", "Said the same sentence again", quoted(sentence),
                          turn=turn.n)
                return
        self.fine(turn.n)


class Cards(Check):
    id, group, title = "cards", TEACH, "Word cards fit the talk"
    about = "The word on a card must have been said in the last 45 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self.after: list[float] = []

    def on(self, e: dict) -> None:
        event = e.get("event") or {}
        if e["k"] != "out" or event.get("type") != "tutor.word" or event.get("source") == "saved":
            return
        lemma = str(event.get("lemma") or "")
        near = [t for t in self.s.turns if t.last > self.s.t - 45
                and any(_same_word(lemma, w) for w in words(t.text))]
        if near:
            self.after.append(max(0.0, self.s.t - near[-1].last))
            self.fine(lemma)
        else:
            self.mark(lemma, "look", f"A card for “{lemma}”, but nobody said it lately")

    def says(self) -> str:
        return many(len(self.good), "card") if self.good else ""


def _plain(word: str) -> str:
    return word.lower().translate(str.maketrans("äöü", "aou"))


_PREFIX = re.compile(r"^(?:zurück|zusammen|vorbei|statt|teil|fern|ein|aus|auf|ab|an|bei|los|mit|nach|"
                     r"vor|weg|weiter|zu|um|hin|her)(?=\w{4})")
_VOWELS = re.compile(r"[aeiouy]+")
_ONE_SOUND = (("sch", "§"), ("ch", "%"), ("ck", "k"))  # "schön" is no form of "schreiben"
# Common verbs whose forms share too little with the word on the card.
_FORMS = {
    "gehen": "ging gegang", "nehmen": "nimm nahm genomm", "essen": "iss ass gegess",
    "stehen": "stand gestand", "bringen": "brach gebrach", "denken": "dach gedach",
    "wissen": "weiss wuss", "treffen": "triff traf", "ziehen": "zog gezog", "sitzen": "sass gesess",
    "haben": "hat hab", "sein": "bin bist ist sind war", "werden": "wird wurd word",
    "tun": "tut tat getan", "mussen": "muss", "konnen": "kann konn", "mogen": "mag moch",
    "schneiden": "schnitt geschnitt", "geben": "gib gab gegeb", "laufen": "lauf lief",
}


def _same_word(lemma: str, said: str) -> bool:
    """Whether what was said may be a form of the word: "fange" (… an) of "anfangen", "spricht"
    of "sprechen". Rather once too often than a false alarm."""
    longest = max(words(lemma), key=len, default=lemma.lower())
    said = _plain(said).replace("ß", "ss")
    heard = {said, said.removeprefix("ge")}
    for word in {longest, _PREFIX.sub("", longest)}:
        word = _plain(word).replace("ß", "ss")
        if any(said.startswith(form) for form in _FORMS.get(word, "").split()):
            return True
        stem = re.sub(r"(?:e?n|e)$", "", word) if len(word) > 4 else word
        start = stem[:6 if stem.startswith("sch") else 4]
        bones = _bones(stem)
        for h in heard:
            if h.startswith(start) or start in h and len(stem) > 3:
                return True
            if stem[:1] == h[:1] and len(bones) > (1 if bones[0] == "§" else 2) and (
                    _bones(h).startswith(bones[:3])):
                return True
    return False


def _bones(word: str) -> str:
    """Its consonants: what stays the same in "sprechen", "spricht", "sprach"."""
    for letters, sound in _ONE_SOUND:
        word = word.replace(letters, sound)
    return _VOWELS.sub("", word)


# ---- The rules --------------------------------------------------------------------------

class Lookups(Check):
    id, group, title = "lookups", RULES, "Looks things up when needed"
    about = ("{tutor} asks the server for your records. An answer must come within 5 seconds, and "
             "there must be something to look up.")

    def __init__(self, story) -> None:
        super().__init__(story)
        self.took: list[float] = []

    def on(self, e: dict) -> None:
        if e["k"] not in ("send", "flow", "result", "lookup"):
            return
        for x in self.s.lookups.values():
            self._look(x, over=e["k"] == "result")

    def _look(self, x: Lookup, over: bool) -> None:
        if x.answered is None:
            if over or self.s.t - x.t > 6.0:
                self.mark(x.id, "bad", "{tutor} asked for a lookup and got no answer",
                          "This makes {tutor} go quiet after “Moment…”.", turn=x.turn)
            return
        if x.id in self.good or x.id in self.marks and self.marks[x.id].get("final"):
            return
        took = x.answered - x.t
        self.took.append(took)
        asked = self.s.turn(x.turn)
        said = quoted(asked.text) if asked is not None else ""
        kind = next((y.what.kind for y in self.s.sends if y.to == x.id), "")
        if kind == "nothing":
            self.mark(x.id, "look", "Looked something up although there was nothing to find", said,
                      turn=x.turn)
        elif kind == "no_records":
            self.mark(x.id, "bad", "Your records could not be opened", said, turn=x.turn)
        elif took > 5.0:
            self.mark(x.id, "look", f"A lookup took {secs(took)}", said, turn=x.turn)
        else:
            self.fine(x.id)
            return
        self.marks[x.id]["final"] = True

    def says(self) -> str:
        return (f"{many(len(self.took), 'lookup')}, at most {secs(max(self.took))}"
                if self.took else "")


class RealNotes(Check):
    id, group, title = "notes", RULES, "“My notes” only when it really looks"
    about = "Marked when {tutor} says so, and nothing is looked up within 8 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._said: dict[int, Turn] = {}

    def turn(self, turn: Turn) -> None:
        if turn.who == "tutor" and _LOOKS_IN_NOTES.search(turn.text):
            self._said[turn.n] = turn

    def on(self, e: dict) -> None:
        for n, turn in list(self._said.items()):
            if any(turn.at - 8 < x.t < turn.at + 8 for x in self.s.lookups.values()):
                self.fine(n)
            elif self.s.t - turn.at > 8 or e["k"] == "result":
                self.mark(n, "bad", "{tutor} says it looks in its notes, but looks nothing up",
                          quoted(turn.text), turn=n)
            else:
                continue
            del self._said[n]

    def says(self) -> str:
        return many(len(self.good), "time") if self.good else ""


class KeepsSecrets(Check):
    id, group, title = "secrets", RULES, "Keeps silent notes to itself"
    about = "Marked when {tutor} reads out a note that is only for {tutor}."
    _LEAK = re.compile(r"\b(?:background note|for you only|do not mention|recast|backend)\b",
                       re.IGNORECASE)
    # What stands in quotation marks in a note is meant to be said.
    _TO_SAY = re.compile(r"\"[^\"]+\"|(?<!\w)'[^']+'(?!\w)")

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        if (leak := self._LEAK.search(turn.text)) is not None:
            self.mark(turn.n, "bad", "Said something that was only for {tutor}",
                      f"“{leak.group()}” in {quoted(turn.text)}", turn=turn.n)
            return
        for x in self.s.sends:
            if x.how == "thinking" and 0 < turn.last - x.t < 120:
                run = shared_run(words(self._TO_SAY.sub(" ", x.text)), turn.words)
                if run >= 6:
                    self.mark(turn.n, "bad", "Read out a silent note", quoted(turn.text),
                              turn=turn.n)
                    return
                self.good.add(x.n)

    def says(self) -> str:
        return many(len(self.good), "silent note") if self.good else ""


class DoesAsTold(Check):
    """What the app told him, and whether it was heard in what he said or did next."""

    id, group, title = "told", RULES, "Does what the app says"
    about = ("After a note or an instruction, the thing itself must be heard: a question, an offer, "
             "a goodbye.")
    # kind -> (seconds, his turns at most, what must be heard, what it is called)
    _WANTED = {
        "easier": (10.0, 1, lambda text, x: "?" in text, "ask an easier question"),
        "idle": (12.0, 1, lambda text, x: "?" in text, "ask whether you are still there"),
        "answer_them": (10.0, 1, lambda text, x: bool(words(text)), "answer you"),
        "begin": (10.0, 1, lambda text, x: bool(words(text)), "begin"),
        "back": (10.0, 1, lambda text, x: bool(words(text)), "say that you are back"),
        "say": (15.0, 2, lambda text, x: shared_run(words(x.what.detail), words(text)) >= max(
            1, len(words(x.what.detail)) - 1), "say the answer for you"),
        "slower": (12.0, 1, lambda text, x: bool(words(text)), "say it again slowly"),
        "explain": (12.0, 1, lambda text, x: bool(words(text)), "explain it"),
        "exam": (None, 4, lambda text, x: _EXAM.search(text) is not None, "ask about your exam"),
        "offer_call": (None, 3, lambda text, x: offers_a_call(text), "offer the next call"),
        "close_now": (18.0, 2, lambda text, x: GOODBYE.search(text) is not None, "say goodbye"),
        "step_out": (18.0, 2, lambda text, x: GOODBYE.search(text) is not None, "say goodbye"),
    }

    def __init__(self, story) -> None:
        super().__init__(story)
        self._open: dict[int, Sent] = {}
        self._seen = 0

    def on(self, e: dict) -> None:
        s = self.s
        for x in s.sends[self._seen:]:
            if x.what.kind in self._WANTED:
                self._open[x.n] = x
        self._seen = len(s.sends)
        if e["k"] not in ("say", "flow", "voice", "result"):
            return
        for n, x in list(self._open.items()):
            within, turns, heard, what = self._WANTED[x.what.kind]
            # (A turn that was being spoken when it came can already do it.)
            his = [t for t in s.turns[max(0, x.turn):] if t.who == "tutor" and t.last > x.t]
            if any(heard(t.text, x) for t in his):
                self.fine(n)
            elif e["k"] == "result":
                pass  # the call was over first
            elif (within is not None and s.t - x.t > within) or (
                    len([t for t in his if t.over and t.at > x.t]) >= turns):
                self.mark(n, "look", f"{{tutor}} did not {what}", f"Told at {clock(self._at(x))}.",
                          turn=x.turn)
            else:
                continue
            del self._open[n]

    def _at(self, x: Sent) -> float:
        return x.t - (self.s.started or 0.0)

    def says(self) -> str:
        return f"{len(self.good)} of {many(len(self.good) + len(self.marks), 'time')}" if (
            self.good) else ""


class OnlyWhatItKnows(Check):
    id, group, title = "honest", RULES, "Does not make up memories"
    about = ("Marked when {tutor} says you told it something, and that is neither in the "
             "instructions nor in this call.")

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        s = self.s
        if _REMEMBERS.search(unquoted(turn.text)):
            claim = s.before(turn, "learner")
            about = [w for w in words(claim.text) if len(w) >= 5 and w not in _COMMON] if (
                claim is not None) else []
            known = _plain(" ".join([s.prompt, *(t.text for t in s.turns[:max(0, turn.n - 1)]),
                                     *(x.text for x in s.lookups.values())]))
            # (The last thing they said is the one meant: "Ich wohne in Bonn. Habe ich dir …")
            if about and _plain(about[-1])[:6] not in known:
                self.mark(turn.n, "bad", "{tutor} says it knew that, but it could not",
                          f"You: {quoted(claim.text)} {{tutor}}: {quoted(turn.text)}", turn=turn.n)
                return
            self.fine(turn.n)
        elif _LAST_TIME.search(unquoted(turn.text)) and s.about.get("sessions") == 0:
            self.mark(turn.n, "bad", "{tutor} talks about a last time, but this is your first call",
                      quoted(turn.text), turn=turn.n)

    @property
    def state(self) -> str:
        found = super().state
        return "ok" if found == "open" and len(self.s.turns) > 4 else found


class NoEmptyPromises(Check):
    id, group, title = "promises", RULES, "Promises only what the app can do"
    about = "Marked when {tutor} promises to send, prepare or practise something between calls."

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor":
            return
        if (found := _PROMISES.search(turn.text)) is not None:
            self.mark(turn.n, "look", "{tutor} promises something for later",
                      quoted(turn.text[found.start():]), turn=turn.n)
        elif turn.n > 4:
            self.good.add(0)


class SaysGoodbye(Check):
    id, group, title = "goodbye", RULES, "Says goodbye at the right time"
    about = ("Only when you want to go or the time is nearly up, with the reason, and not in place "
             "of an answer. When the time ends the call, {tutor} must have said goodbye. And once "
             "you both have, it must be over in a few seconds.")
    NEAR = 50.0
    SOON = 9.0

    def __init__(self, story) -> None:
        super().__init__(story)
        self._said_at: float | None = None
        self._parting = Parting()

    def turn(self, turn: Turn) -> None:
        if turn.who != "tutor" or GOODBYE.search(turn.text) is None:
            return
        s = self.s
        self._said_at = turn.last
        if any(x.what.kind in ("scene_ends", "step_out") for x in s.sends):
            self.fine(turn.n)  # a rehearsal has an end of its own
            return
        yours = [t for t in s.turns[max(0, turn.n - 4):turn.n] if t.who == "learner"]
        # (One word can be cut in two by his own: "tsch", "üss".)
        for text in (" ".join(t.text for t in yours), "".join(t.text for t in yours)):
            if (GOODBYE.search(text) or is_leaving(text)) and not _STAYS.search(text):
                self.fine(turn.n)
                return
        left = None if s.limit is None or s.started is None else s.limit - (turn.at - s.started)
        asked = yours[-1] if yours and _ASKS.search(yours[-1].text) else None
        if left is None or left > self.NEAR:
            planned = s.item("did:call:next")  # "Bis morgen um sechs, tschüss!"
            just = planned is not None and turn.at - planned["t"] < 30
            self.mark(turn.n, "look" if just else "bad",
                      "{tutor} said goodbye, but nobody wanted to stop",
                      quoted(turn.text) + (f" ({clock(left)} min left)" if left else ""),
                      turn=turn.n)
        elif asked is not None and len(turn.sentences) <= 3 and not _TIME.search(turn.text):
            self.mark(turn.n, "bad", "You asked something, and {tutor} just said goodbye",
                      f"You: {quoted(asked.text)} {{tutor}}: {quoted(turn.text)}", turn=turn.n)
        elif not _TIME.search(" ".join(t.text for t in s.turns[max(0, turn.n - 3):turn.n + 1]
                                       if t.who == "tutor")):
            self.mark(turn.n, "look", "{tutor} said goodbye without saying that the time is up",
                      quoted(turn.text), turn=turn.n)
        else:
            self.fine(turn.n)

    def on(self, e: dict) -> None:
        if e["k"] == "say":
            self._parting.add(e["who"], e["d"], e["t"])
        if e["k"] != "result":
            return
        if (since := self._parting.since) is not None and self._parting.firm and (
                not self.s.role_play and self.s.reason != "client" and e["t"] - since > self.SOON):
            self.mark("long", "look", f"The call went on for {secs(e['t'] - since)} after you had "
                      "both said goodbye")
        if self.s.reason not in ("limit", "allowance"):
            return
        if self._said_at is None or e["t"] - self._said_at > 90:
            self.mark("end", "bad", "The time ran out, and {tutor} never said goodbye")
        last = self.s.spans["tutor"][-1] if self.s.spans["tutor"] else None
        if last is not None and last.to is not None and e["t"] - last.to < 0.2:
            self.mark("cut", "look", "The call ended in the middle of {tutor}'s sentence")


class OffersNextCall(Check):
    id, group, title = "next_call", RULES, "Offers the next call"
    about = "Once, near the end of a longer free conversation. Marked when it never comes."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._offers: set[int] = set()
        self._set = False

    def on(self, e: dict) -> None:
        s = self.s
        if e["k"] == "call" and (s.role_play or s.about.get("offers") is False):
            self.unused = ("There is none in a role play" if s.role_play
                           else "The app does not ask for it this time")
        elif e["k"] == "out" and (e.get("event") or {}).get("type") == "tutor.call":
            self._set = bool(e["event"].get("at"))
            self.fine(0)
        elif e["k"] == "result" and not self.unused and not self.good:
            if s.reason in ("limit", "allowance") and (s.limit or 0) >= 240:
                self.mark(0, "look", "{tutor} never offered the next call")

    def turn(self, turn: Turn) -> None:
        if turn.who == "tutor" and offers_a_call(turn.text) and not self.unused:
            self._offers.add(turn.n)
            self.fine(0)
            if len(self._offers) == 4:
                self.mark(1, "look", "{tutor} has offered the next call four times", turn=turn.n)

    def says(self) -> str:
        return "set" if self._set else "offered" if self._offers else ""


class HelpsQuickly(Check):
    id, group, title = "help", RULES, "Help comes quickly"
    about = "After a tap on “Hilfe”, words must be there within 4 seconds."

    def __init__(self, story) -> None:
        super().__init__(story)
        self._asked: dict[object, tuple[float, int]] = {}
        self.took: list[float] = []

    def on(self, e: dict) -> None:
        event = e.get("event") or {}
        if e["k"] == "in" and event.get("type") == "call.help" and event.get("want") == "words":
            self._asked[event.get("id")] = e["t"], self.s.turn_now
        elif e["k"] == "out" and event.get("type") == "tutor.help" and event.get("id") in self._asked:
            at, turn = self._asked.pop(event["id"])
            took = e["t"] - at
            self.took.append(took)
            if "Noch einmal, bitte." in [x.get("de") for x in event.get("answers") or []]:
                self.mark(event["id"], "look", "Help could not be written: fixed phrases were shown",
                          turn=turn)
            elif took > 4.0:
                self.mark(event["id"], "look", f"Help came only after {secs(took)}", turn=turn)
            else:
                self.fine(event["id"])
        elif e["k"] in ("flow", "result"):
            for id, (at, turn) in list(self._asked.items()):
                if e["t"] - at > 7.0:
                    del self._asked[id]
                    self.mark(id, "bad", "You asked for help, and none came", turn=turn)

    def says(self) -> str:
        return f"{many(len(self.took), 'time')}, at most {secs(max(self.took))}" if (
            self.took) else ""


# ---- A model's opinion (app/watch/judge.py) ------------------------------------------------

class SecondOpinion(Check):
    id, group, title = "opinion", OPINION, "A second opinion on every answer"
    about = ("A small model reads each answer of {tutor}'s: does it answer you, does it fit your "
             "level, is it true, is the German right? It can be wrong itself.")

    def on(self, e: dict) -> None:
        if e["k"] == "call" and "judge" in e:
            self.unused = None if e["judge"] else "Switched off"
        if e["k"] != "judged":
            return
        if e.get("failed"):
            return
        for i, wrong in enumerate(e.get("wrong") or []):
            self.mark(f"{e['turn']}.{i}", "look", wrong["what"], clip(wrong["why"], 300),
                      turn=e["turn"])
        if not e.get("wrong"):
            self.fine(e["turn"])

    def says(self) -> str:
        n = len(self.good) + len({str(k).split(".")[0] for k in self.marks})
        return f"{len(self.good)} of {many(n, 'answer')} right" if n else ""


CHOICES: tuple[type[Check], ...] = (
    Opens, Replies, LetsFinish, Stops, GivesTime, TurnSign, Hears, NoEcho, LetsTalk,
    Short, OneQuestion, Mistakes, RightIsRight, Level, Keeps, NoRepeats, Cards,
    Lookups, RealNotes, KeepsSecrets, DoesAsTold, OnlyWhatItKnows, NoEmptyPromises,
    SaysGoodbye, OffersNextCall, HelpsQuickly,
    SecondOpinion,
)
