"""The turn goes back to the learner: two silent notes to the tutor.

**Check-in.** Learners rarely take the word by themselves; they answer. So after a few
exchanges the tutor is told of something from this very talk that the learner hasn't
used yet, and asks one question that needs it: a word he has explained, or a rule they
got wrong before. A word they have said themselves isn't one, nor a rule they have got
right since.

**Short answers.** When his turns become long he is told so, once, and that one sentence
and a question are enough. An answer to a question of the learner's may be long.

Rules only, no model: both read what the analyzer has found anyway. A note says what is
open, never "say this now", and none comes within a minute of another one (the
reminder's, the coach's). None in a role play, and none once they are saying goodbye.
An extra of its own: `check_in` (app/core/features.py)."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.brain.analyzer import Analysis, Mistake
from app.brain.base import quote, thinking
from app.brain.catalog import OTHER, describe, worth_pointing_out
from app.brain.exchanges import is_backchannel
from app.brain.memory import WordMemory
from app.brain.reminder import is_leaving
from app.learners.schemas import CefrLevel, Corrections, Learner
from app.live.extras import Extra, Moment
from app.sessions.transcript import Turn

if TYPE_CHECKING:
    from app.brain.session import LiveSessionBrain

_WORDS = ("noun", "verb", "adjective", "adverb")
_FOR_YOU = "Background note for you only; do not mention it. "


@dataclass(frozen=True)
class CheckInRules:
    after: int = 4  # exchanges before the first, and between two
    ripe: int = 2  # exchanges since the word or the mistake: not what he just drilled
    most: int = 3
    gap: float = 60.0  # seconds since any other silent note
    # He gets long: so many of his last turns with more words than this.
    long_words: int = 25
    long_turns: int = 2
    of_turns: int = 4
    most_short: int = 2


@dataclass
class _Open:
    """Something from this talk they haven't used themselves yet."""

    key: str
    note: str
    at: int  # the exchange it came up in
    word: str | None = None


class CheckIn:
    """One call's check-ins (a `BrainPart`, app/live/extras.py)."""

    def __init__(self, learner: Learner, rules: CheckInRules = CheckInRules()) -> None:
        self.learner = learner
        self.rules = rules
        self.brain: LiveSessionBrain | None = None
        self.sent: list[str] = []
        self.told_short = 0
        self._exchanges = 0
        self._last = 0  # the exchange of the last check-in
        self._open: dict[str, _Open] = {}
        self._done: set[str] = set()
        self._judged = -1  # his turns up to here have been looked at for their length

    def attach(self, brain: "LiveSessionBrain") -> None:
        self.brain = brain

    def heard(self, raw: str) -> None: ...

    def on_app(self, event: dict) -> None: ...

    def analysed(self, a: Analysis) -> Analysis:
        self._exchanges += 1
        self._collect(a)
        brain, rules = self.brain, self.rules
        if brain is None or brain.next_call is not None or not brain.may_note(rules.gap):
            return a
        if any(t.speaker == "learner" and is_leaving(t.text) for t in brain.recent(4)):
            return a
        if (item := self._due()) is not None:
            self._last = self._exchanges
            self._done.add(item.key)
            del self._open[item.key]
            self._note(item.note)
        elif self._is_long(brain.turns):
            self.told_short += 1
            self._note(short_note(_who(self.learner)))
        return a

    # ---- Something from the talk ----------------------------------------------------

    def _collect(self, a: Analysis) -> None:
        for key in a.right:
            self._open.pop(key, None)
            self._done.add(key)
        who = _who(self.learner)
        for w in a.words:
            if w.pos in _WORDS and " " not in w.lemma:
                self._keep(_Open(w.lemma, word_note(who, w), self._exchanges, w.lemma))
        # (Beginners, and who wants light corrections, practise no rules here.)
        if self.learner.level == CefrLevel.A0 or self.learner.corrections == Corrections.LIGHT:
            return
        for m in a.sure:
            if m.key != OTHER and worth_pointing_out(m.key, self.learner.level) and (
                    note := rule_note(who, m)):
                self._keep(_Open(m.key, note, self._exchanges))

    def _keep(self, item: _Open) -> None:
        if item.key not in self._done:
            self._open[item.key] = item

    def _due(self) -> _Open | None:
        rules = self.rules
        if len(self.sent) - self.told_short >= rules.most:
            return None
        if self._exchanges - self._last < rules.after:
            return None
        said = [t.text for t in self.brain.recent(200) if t.speaker == "learner"]
        for item in [x for x in self._open.values() if x.word and _uses(x.word, said)]:
            del self._open[item.key]  # they can say it
        ripe = [x for x in self._open.values() if self._exchanges - x.at >= rules.ripe]
        # A word first: a rule asked for again and again becomes a drill.
        return max(ripe, key=lambda x: (x.word is not None, x.at), default=None)

    # ---- His length -----------------------------------------------------------------------

    def _is_long(self, turns: list[Turn]) -> bool:
        rules = self.rules
        if self.told_short >= rules.most_short:
            return False
        his = [t for before, t in zip([None, *turns], turns)
               if t.speaker == "tutor" and not is_backchannel(t)
               and not (before is not None and "?" in before.text)][-rules.of_turns:]
        long = [t for t in his if t.seq > self._judged and len(t.text.split()) > rules.long_words]
        if len(long) < rules.long_turns:
            return False
        self._judged = his[-1].seq
        return True

    def _note(self, text: str) -> None:
        self.sent.append(text)
        self.brain.tasks.spawn(self.brain.to_tutor(thinking(None, text)), "check-in")


def _uses(lemma: str, said: list[str]) -> bool:
    """Whether they have said it, in any of its usual forms."""
    stem = lemma.lower().removesuffix("en")
    stem = stem[:max(4, len(stem) - 1)]
    return any(w.strip(".,!?;:„“”\"'").startswith(stem)
               for text in said for w in text.lower().split())


def _who(learner: Learner) -> str:
    return quote(learner.display_name, max_words=3) or "the learner"


def word_note(who: str, w: WordMemory) -> str:
    return (f"{_FOR_YOU}Earlier in this talk {who} met the word '{w.shown()}' and hasn't used "
            "it yet. When your next thought is finished, ask one short question that they can "
            "answer with this word. Don't say it for them first; help if they don't find it.")


def rule_note(who: str, m: Mistake) -> str | None:
    said, correct = quote(m.said), quote(m.correct)
    if not said or not correct:
        return None
    return (f"{_FOR_YOU}Earlier in this talk {who} said '{said}' for '{correct}' "
            f"({describe(m.key)}). When your next thought is finished, ask one short question "
            "about something new whose answer needs this again. Don't name the rule. If they "
            "get it right, be glad and go on.")


def short_note(who: str) -> str:
    return (f"{_FOR_YOU}Your last turns were long. {who[:1].upper() + who[1:]} learns by "
            "speaking: for the next turns one short sentence and one open question are enough.")


class CheckInExtra(Extra):
    name = "check_in"

    def part(self, m: Moment) -> CheckIn | None:
        return None if m.call.scripted else CheckIn(m.learner)
