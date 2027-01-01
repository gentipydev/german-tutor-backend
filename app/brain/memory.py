"""What Nico remembers about a learner, as plain data. Pure: no I/O.

`LearnerMemory` is loaded once when a session starts. It goes into the prompt
(app/tutor/persona.py) and is what the delegation desk answers from."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.brain.base import quote
from app.brain.catalog import OTHER, describe
from app.brain.mastery import MasteryRule, holds, mastered

MAX_ACTIVE = 3
MAX_IMPROVING = 2
MAX_WORDS = 8

_LONG_AGO = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Example:
    said: str
    correct: str


@dataclass(frozen=True)
class PatternMemory:
    key: str
    occurrences: int
    sessions_seen: int
    status: str = "active"  # active, improving, resolved
    examples: tuple[Example, ...] = ()
    last_seen_at: datetime | None = None

    @property
    def description(self) -> str:
        return describe(self.key)


@dataclass(frozen=True)
class WordMemory:
    lemma: str
    pos: str = "other"
    article: str | None = None
    gloss: str | None = None
    source: str = "taught"  # taught, asked, saved
    saved_at: datetime | None = None
    last_seen_at: datetime | None = None

    @property
    def german(self) -> str:
        """"das Brötchen"."""
        return f"{self.article} {self.lemma}" if self.article else self.lemma

    def shown(self) -> str:
        """"das Brötchen (bread roll)"."""
        gloss = quote(self.gloss, max_words=6) if self.gloss else None
        return f"{self.german} ({gloss})" if gloss else self.german


@dataclass(frozen=True)
class LearnerMemory:
    # False: the records couldn't be read. Nothing may then be said about
    # them, least of all that this is a first conversation.
    loaded: bool = True
    patterns: tuple[PatternMemory, ...] = ()  # active, most important first
    improving: tuple[PatternMemory, ...] = ()
    words: tuple[WordMemory, ...] = ()  # most recent first
    word_count: int = 0
    sessions: int = 0  # earlier conversations
    minutes: float = 0.0  # their length in total
    last_summary: str | None = None
    last_summary_at: datetime | None = None
    # Every pattern a correct use counts for where the rules are learnt: all that aren't
    # mastered yet, and those due to be looked at again (app/brain/mastery.py).
    # For the analyzer alone; the prompt keeps to the few above.
    watched: tuple[str, ...] = ()
    # A corrected sentence of theirs they said again after the last conversation
    # (app/say_again/): this one may bring it back.
    say_again: str | None = None

    @property
    def empty(self) -> bool:
        return not (self.patterns or self.improving or self.words or self.say_again)


UNLOADED = LearnerMemory(loaded=False)


def snapshot(
    patterns: Iterable[PatternMemory],
    words: Sequence[WordMemory],
    *,
    word_count: int,
    sessions: int,
    seconds: float,
    last_summary: str | None = None,
    last_summary_at: datetime | None = None,
    now: datetime | None = None,
    watched: Iterable[str] = (),
    say_again: str | None = None,
) -> LearnerMemory:
    """The memory a session starts with: the few active patterns that matter
    most (often and lately), the ones getting better, the newest words."""
    now = now or datetime.now(UTC)
    shown = [p for p in patterns if p.key != OTHER]
    active = sorted((p for p in shown if p.status == "active"),
                    key=lambda p: _weight(p, now), reverse=True)
    improving = sorted((p for p in shown if p.status == "improving"),
                       key=lambda p: p.last_seen_at or _LONG_AGO, reverse=True)
    recent = sorted(words, key=lambda w: w.last_seen_at or _LONG_AGO, reverse=True)
    return LearnerMemory(
        loaded=True,
        patterns=tuple(active[:MAX_ACTIVE]),
        improving=tuple(improving[:MAX_IMPROVING]),
        words=tuple(recent[:MAX_WORDS]),
        word_count=word_count,
        sessions=sessions,
        minutes=round(seconds / 60, 1),
        last_summary=last_summary,
        last_summary_at=last_summary_at,
        watched=tuple(watched),
        say_again=say_again,
    )


def _weight(p: PatternMemory, now: datetime) -> float:
    """How often, halved for every two weeks since it was last seen."""
    days = (now - p.last_seen_at).total_seconds() / 86400 if p.last_seen_at else 365
    return p.occurrences * 0.5 ** (max(days, 0) / 14)


# Half of a learner's last answers above their level: they can do more than it says. All
# four in a row, as it was, never came about in a talk of 33 answers (2026-12-25).
LAST_ANSWERS, SAY_SO = 6, 3


@dataclass
class Today:
    """This session's tallies, from findings the analyzer is sure of
    (confidence >= 0.8). Read by the delegation desk and the coach."""

    exchanges: int = 0  # learner turns analysed
    slips: dict[str, int] = field(default_factory=dict)  # pattern -> times
    examples: dict[str, Example] = field(default_factory=dict)  # the latest
    correct: dict[str, int] = field(default_factory=dict)  # pattern -> times
    words: list[WordMemory] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)  # each answer: below, at, above
    too_easy: bool = False  # they have said that it is

    def spoke(self, level: str) -> None:
        if level in ("below", "at", "above"):  # (the rest says nothing about it)
            self.levels.append(level)

    @property
    def leaning(self) -> str | None:
        """"above" or "below" their level, once their last answers say so: enough of
        them, and none the other way."""
        last = self.levels[-LAST_ANSWERS:]
        for way, other in (("above", "below"), ("below", "above")):
            if last.count(way) >= SAY_SO and other not in last:
                return way
        return None

    def slip(self, key: str, example: Example | None) -> int:
        self.slips[key] = self.slips.get(key, 0) + 1
        if example is not None:
            self.examples[key] = example
        return self.slips[key]

    def right(self, key: str) -> None:
        self.correct[key] = self.correct.get(key, 0) + 1

    def met(self, word: WordMemory) -> None:
        key = (word.lemma.lower(), word.pos)
        if all((w.lemma.lower(), w.pos) != key for w in self.words):
            self.words.append(word)


# ---- Folding a session into lasting memory (the review, app/brain/review.py) ----

CLEAN_TO_RESOLVE = 3  # clean sessions in a row after which a pattern is resolved
MAX_EXAMPLES = 5


@dataclass
class PatternState:
    """A learner_mistakes row, as data."""

    key: str
    occurrences: int = 0
    sessions_seen: int = 0
    correct_uses: int = 0
    clean_sessions: int = 0
    status: str = "active"
    examples: list[dict] = field(default_factory=list)  # {said, correct, session_id, at}
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    last_session_id: object = None
    # The evidence, where the rules are learnt (app/brain/mastery.py): when they last slipped,
    # and since then the correct uses, the different days they were on, the first
    # and the last conversation; `clean_after`: `occurrences` when it began.
    slipped_at: datetime | None = None
    clean_uses: int = 0
    clean_days: int = 0
    clean_since: datetime | None = None
    last_clean_at: datetime | None = None
    clean_after: int | None = None
    # Mastered since, and due to be looked at again.
    resolved_at: datetime | None = None
    recheck_at: datetime | None = None
    # When the old count (`status`, `clean_sessions`) last changed.
    counted_at: datetime | None = None
    updated_at: datetime | None = None
    changed: bool = False

    def forget_evidence(self) -> None:
        self.clean_uses = self.clean_days = 0
        self.clean_since = self.last_clean_at = self.clean_after = None
        self.resolved_at = self.recheck_at = None


@dataclass
class WordState:
    """A learner_words row, as data."""

    lemma: str
    pos: str
    article: str | None = None
    gloss: str | None = None
    source: str = "taught"
    saved_at: datetime | None = None
    times_seen: int = 0
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    first_session_id: object = None
    changed: bool = False
    # The topic that brought it (app/topics); None: none.
    topic_id: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.lemma.lower(), self.pos)


def fold_patterns(
    states: dict[str, PatternState],
    slips: dict[str, list[Example]],
    right: dict[str, int],
    *,
    session_id: object,
    at: datetime,
    spoken_at: datetime | None = None,
    rule: MasteryRule | None = None,
    also: Mapping[str, int] | None = None,
) -> dict[str, PatternState]:
    """One session's sure, unrejected mistakes and correct uses, folded in:
    - a new pattern starts active;
    - a session with a slip adds its slips to occurrences and 1 to
      sessions_seen, keeps the last five examples, and makes it active again
      with no clean sessions;
    - a session with correct uses and no slip is a clean session: one or two
      in a row mean improving, three mean resolved.

    Beside that old count, where the rules are learnt (`rule`), the evidence since the
    last slip (app/brain/mastery.py). It goes by `also`, too: the correct uses of the
    patterns the tutor's list doesn't name. `at` is now; `spoken_at` when they
    talked (a review may come late), which is what counts for it."""
    spoken, also = spoken_at or at, also or {}
    for key, examples in slips.items():
        if not examples:
            continue
        s = states.get(key) or PatternState(key, first_seen_at=at)
        if rule is not None:
            _slip(s, len(examples), spoken)
        s.occurrences += len(examples)
        s.sessions_seen += 1
        s.examples = (s.examples + [
            {"said": e.said, "correct": e.correct, "session_id": str(session_id),
             "at": at.isoformat()} for e in examples
        ])[-MAX_EXAMPLES:]
        s.clean_sessions = 0
        s.status = "active"
        s.last_seen_at = s.counted_at = at
        s.last_session_id = session_id
        s.changed = True
        states[key] = s
    for key in dict.fromkeys([*right, *also]):
        s = states.get(key)
        if s is None or slips.get(key):
            continue  # never a problem, or not clean today
        # (Asked before the old count moves.)
        held, n = mastered(s, rule.came if rule else None), right.get(key, 0)
        if n > 0:
            s.correct_uses += n
            s.clean_sessions += 1
            s.status = "resolved" if s.clean_sessions >= CLEAN_TO_RESOLVE else "improving"
            s.counted_at = at
            s.changed = True
        if rule is not None and (uses := n + also.get(key, 0)) > 0:
            _use(s, uses, spoken, at, rule, held)
        if s.changed and s.counted_at is None:
            s.counted_at = s.updated_at  # (only the evidence moved)
    return states


def _slip(s: PatternState, slips: int, spoken: datetime) -> None:
    """The evidence after a conversation with slips: it begins anew, unless all
    of it is from later conversations (this one is reviewed late)."""
    if holds(s) and s.clean_since is not None and spoken < s.clean_since:
        s.clean_after = s.occurrences + slips
    else:
        s.forget_evidence()
    s.slipped_at = max(s.slipped_at or spoken, spoken)


def _use(s: PatternState, uses: int, spoken: datetime, at: datetime,
         rule: MasteryRule, held: bool) -> None:
    """The evidence after a conversation in which it was used right."""
    if held:  # mastered: used right when it was due to be looked at, it holds
        if s.recheck_at is None or spoken >= s.recheck_at:
            s.recheck_at = rule.look_again(spoken, s.resolved_at or s.last_seen_at)
            s.changed = True
        return
    if s.slipped_at is not None and spoken < s.slipped_at:
        return  # they slipped after it
    if not holds(s):
        s.forget_evidence()
        s.clean_after = s.occurrences
    s.clean_uses += uses
    if s.last_clean_at is None or s.last_clean_at.date() < spoken.date():
        s.clean_days += 1
    s.clean_since = min(s.clean_since or spoken, spoken)
    s.last_clean_at = max(s.last_clean_at or spoken, spoken)
    s.changed = True
    if rule.met(s.clean_uses, s.clean_days, s.clean_since, s.last_clean_at):
        s.resolved_at, s.recheck_at = at, rule.look_again(at, None)


def fold_words(
    states: dict[tuple[str, str], WordState],
    words: Sequence[WordMemory],
    *,
    session_id: object,
    at: datetime,
) -> dict[tuple[str, str], WordState]:
    """The session's words, merged on (lower-cased lemma, part of speech):
    counted once per session (a word first written in this very session, as
    when they saved it, is already counted); an article or gloss fills a gap,
    never overwrites; a word they saved stays saved."""
    seen: set[tuple[str, str]] = set()
    for w in words:
        key = (w.lemma.lower(), w.pos)
        if key in seen:
            continue
        seen.add(key)
        s = states.get(key)
        if s is None:
            s = states[key] = WordState(
                lemma=w.lemma, pos=w.pos, article=w.article, gloss=w.gloss,
                source=w.source, first_seen_at=at, first_session_id=session_id,
            )
            s.times_seen = 1
        else:
            s.article = s.article or w.article
            s.gloss = s.gloss or w.gloss
            if s.first_session_id != session_id:
                s.times_seen += 1
        s.last_seen_at = at
        s.changed = True
    return states
