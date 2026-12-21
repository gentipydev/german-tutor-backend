"""What Nico remembers about a learner, as plain data. Pure: no I/O.

`LearnerMemory` is loaded once when a session starts. It goes into the prompt
(app/tutor/persona.py) and is what the delegation desk answers from."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.brain.base import quote
from app.brain.catalog import OTHER, describe
from app.brain.mastery import THREE_TALKS, MasteryRule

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

    def shown(self) -> str:
        """"das Brötchen (bread roll)"."""
        word = f"{self.article} {self.lemma}" if self.article else self.lemma
        gloss = quote(self.gloss, max_words=6) if self.gloss else None
        return f"{word} ({gloss})" if gloss else word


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
    # Every pattern a correct use counts for: all that are active or getting
    # better, and the mastered ones due to be looked at again. For the
    # analyzer alone; the prompt keeps to the few above.
    watched: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.patterns or self.improving or self.words)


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
    due_again: Iterable[str] = (),
) -> LearnerMemory:
    """The memory a session starts with: the few active patterns that matter
    most (often and lately), the ones getting better, the newest words. What
    is only watched is all of them, and `due_again`: mastered patterns whose
    time to be looked at has come."""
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
        watched=tuple(dict.fromkeys(
            [*(p.key for p in active), *(p.key for p in improving),
             *(k for k in due_again if k != OTHER)])),
    )


def _weight(p: PatternMemory, now: datetime) -> float:
    """How often, halved for every two weeks since it was last seen."""
    days = (now - p.last_seen_at).total_seconds() / 86400 if p.last_seen_at else 365
    return p.occurrences * 0.5 ** (max(days, 0) / 14)


@dataclass
class Today:
    """This session's tallies, from findings the analyzer is sure of
    (confidence >= 0.8). Read by the delegation desk and the coach."""

    exchanges: int = 0  # learner turns analysed
    slips: dict[str, int] = field(default_factory=dict)  # pattern -> times
    examples: dict[str, Example] = field(default_factory=dict)  # the latest
    correct: dict[str, int] = field(default_factory=dict)  # pattern -> times
    words: list[WordMemory] = field(default_factory=list)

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

# Clean sessions in a row after which a pattern is resolved, for B1 and above
# (and for an app from before 2026-12-21): app/brain/mastery.py.
CLEAN_TO_RESOLVE = THREE_TALKS.talks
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
    # The evidence since the last slip (app/brain/mastery.py): correct uses,
    # the different days they were on, the first and the last conversation.
    clean_uses: int = 0
    clean_days: int = 0
    clean_since: datetime | None = None
    last_clean_at: datetime | None = None
    # Mastered since, and due to be looked at again.
    resolved_at: datetime | None = None
    recheck_at: datetime | None = None
    changed: bool = False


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
    rule: MasteryRule = THREE_TALKS,
) -> dict[str, PatternState]:
    """One session's sure, unrejected mistakes and correct uses, folded in:
    - a new pattern starts active;
    - a session with a slip adds its slips to occurrences and 1 to
      sessions_seen, keeps the last five examples, and makes it active again
      with no clean sessions: the evidence starts anew;
    - a session with correct uses and no slip is a clean session: the pattern
      is improving, and resolved once `rule` is met (for the learner's level:
      app/brain/mastery.py). One that is resolved stays so; used right when it
      was due to be looked at, it is due again later.

    `at` is now; `spoken_at` when they talked (a review may come late), which
    is what counts for the days."""
    spoken = spoken_at or at
    for key, examples in slips.items():
        if not examples:
            continue
        s = states.get(key) or PatternState(key, first_seen_at=at)
        s.occurrences += len(examples)
        s.sessions_seen += 1
        s.examples = (s.examples + [
            {"said": e.said, "correct": e.correct, "session_id": str(session_id),
             "at": at.isoformat()} for e in examples
        ])[-MAX_EXAMPLES:]
        s.clean_sessions = s.clean_uses = s.clean_days = 0
        s.clean_since = s.last_clean_at = s.resolved_at = s.recheck_at = None
        s.status = "active"
        s.last_seen_at = at
        s.last_session_id = session_id
        s.changed = True
        states[key] = s
    for key, n in right.items():
        s = states.get(key)
        if s is None or n <= 0 or slips.get(key):
            continue  # never a problem, or not clean today
        s.correct_uses += n
        s.clean_sessions += 1
        s.clean_uses += n
        if s.last_clean_at is None or s.last_clean_at.date() != spoken.date():
            s.clean_days += 1
        s.clean_since = min(s.clean_since or spoken, spoken)
        s.last_clean_at = max(s.last_clean_at or spoken, spoken)
        if s.status == "resolved":
            if s.recheck_at is None or spoken >= s.recheck_at:
                s.recheck_at = rule.look_again(spoken, s.resolved_at)
        elif rule.met(s.clean_sessions, s.clean_uses, s.clean_days, s.clean_since,
                      s.last_clean_at):
            s.status = "resolved"
            s.resolved_at = at
            s.recheck_at = rule.look_again(at, None)
        else:
            s.status = "improving"
        s.changed = True
    return states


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
