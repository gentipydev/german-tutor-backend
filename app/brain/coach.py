"""Whispers: rare, silent background notes to Nico (`session.thinking.append`),
so he can come back to a mistake the learner keeps making, gently and later.
Rules only, no I/O; the hub sends what `next_whisper()` returns, and only
while the delegation desk isn't busy (a note would cancel his "Moment").

A whisper is a fact, never a request to speak: its wording avoids anything
that reads as "say this now"."""

from dataclasses import dataclass, field

from app.brain.analyzer import Analysis, Mistake
from app.brain.base import quote
from app.brain.catalog import OTHER, describe, worth_pointing_out
from app.brain.memory import LearnerMemory, Today
from app.learners.languages import language_name
from app.learners.schemas import CefrLevel, Corrections, Learner

CLEAR = 0.9  # a first slip is whispered about only this sure, and only when thorough

# How a mistake is handled in a Sprechzeit's role play.
IN_ROLE = ("recast it once, inside the role play, without explaining the rule, and "
           "stay in your role.")


@dataclass(frozen=True)
class CoachRules:
    gap: float = 60.0  # seconds between any two whispers
    pattern_gap: float = 300.0  # between two about the same pattern
    per_pattern: int = 2
    per_session: int = 6
    level_after: int = 4  # exchanges judged alike before a note about the level


@dataclass(frozen=True)
class Whisper:
    kind: str  # mistake, level
    key: str | None
    text: str


@dataclass
class CoachState:
    last_at: float | None = None
    sent: int = 0
    by_pattern: dict[str, list[float]] = field(default_factory=dict)
    levels: list[str] = field(default_factory=list)  # each exchange: below, at, above
    level_sent: bool = False

    def record(self, w: Whisper, now: float) -> None:
        self.last_at = now
        self.sent += 1
        if w.key:
            self.by_pattern.setdefault(w.key, []).append(now)
        if w.kind == "level":
            self.level_sent = True


def next_whisper(
    a: Analysis,
    *,
    learner: Learner,
    memory: LearnerMemory,
    today: Today,
    state: CoachState,
    now: float,
    rules: CoachRules = CoachRules(),
    mission: bool = False,
) -> Whisper | None:
    """The one whisper this analysis is worth, if any. `today` already counts
    this analysis's findings. In a unit's Sprechzeit (`mission`) a whisper
    keeps to the role play: a mistake is recast within the role, never
    explained, and a learner who finds it hard gets two answers to choose
    from."""
    if a.level in ("below", "at", "above"):
        state.levels.append(a.level)
    if state.sent >= rules.per_session:
        return None
    if state.last_at is not None and now - state.last_at < rules.gap:
        return None
    who = learner.display_name or "the learner"
    if learner.level != CefrLevel.A0:
        for m in a.sure:
            if _worth_it(m, learner, memory, today, state, now, rules):
                text = _mistake_text(m, who, memory, today)
                if mission:
                    text = text.replace("recast it gently, once.", IN_ROLE)
                return Whisper("mistake", m.key, text)
    w = _level_whisper(learner, who, state, rules)
    if w is not None and mission and "finds" in w.text:
        w = Whisper(w.kind, w.key, w.text.rstrip(".") + ", and offer two answers to "
                    "choose from.")
    return w


def _worth_it(m: Mistake, learner: Learner, memory: LearnerMemory, today: Today,
              state: CoachState, now: float, rules: CoachRules) -> bool:
    if m.key == OTHER or m.tutor_corrected or not worth_pointing_out(m.key, learner.level):
        return False
    times = state.by_pattern.get(m.key, [])
    if len(times) >= rules.per_pattern or (times and now - times[-1] < rules.pattern_gap):
        return False
    earlier = _earlier(memory, m.key)
    sessions = earlier.sessions_seen if earlier else 0
    twice_today = today.slips.get(m.key, 0) >= 2
    if learner.corrections == Corrections.LIGHT:
        return m.blocks_meaning or sessions >= 2
    if earlier is not None or twice_today:
        return True
    return learner.corrections == Corrections.THOROUGH and m.confidence >= CLEAR


def _earlier(memory: LearnerMemory, key: str):
    if not memory.loaded:
        return None
    return next((p for p in (*memory.patterns, *memory.improving) if p.key == key), None)


def _mistake_text(m: Mistake, who: str, memory: LearnerMemory, today: Today) -> str:
    said, correct = quote(m.said), quote(m.correct)
    example = f" ('{said}' → '{correct}')" if said and correct else ""
    if _earlier(memory, m.key) is not None:
        today_part = (f" Today they said '{said}' (correct: '{correct}')."
                      if said and correct else "")
        return ("Background note for you only; do not mention it. "
                f"{_cap(who)} often gets this wrong: {describe(m.key)}.{today_part} "
                "The next time it comes up, recast it gently, once.")
    n = today.slips.get(m.key, 1)
    times = "Twice" if n == 2 else f"{n} times" if n > 2 else "Once"
    return ("Background note for you only; do not mention it. "
            f"{times} today {who} got this wrong: {describe(m.key)}{example}. "
            "When it comes up again, recast it gently, once.")


def _level_whisper(learner: Learner, who: str, state: CoachState,
                   rules: CoachRules) -> Whisper | None:
    if state.level_sent or len(state.levels) < rules.level_after:
        return None
    last = state.levels[-rules.level_after:]
    level = str(learner.level)
    if all(x == "above" for x in last):
        return Whisper("level", None, (
            f"Background note for you only: {who} copes easily at {level}. You can use "
            "slightly longer sentences and a few new words."))
    if all(x == "below" for x in last):
        language = language_name(learner.explanation_language)
        return Whisper("level", None, (
            f"Background note for you only: {who} finds {level} hard today. Use shorter, "
            f"simpler sentences and more {language} support."))
    return None


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]
