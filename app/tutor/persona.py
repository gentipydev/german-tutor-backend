"""The tutor's prompt. Lives on the server so it can change without an app
release, and so it is personalised per learner: who they are, their level
and goals, how they like to be taught, and what happened last time."""

from collections.abc import Iterable
from datetime import UTC, datetime

from app.learners.languages import language_name
from app.learners.schemas import (
    Address,
    CefrLevel,
    Corrections,
    ExplanationAmount,
    Goal,
    History,
    Learner,
    LearningStyle,
    LevelSource,
    Pace,
)

_BASE = """\
You are Nico, a warm, patient German tutor with a calm voice, talking
face to face with a learner in a mobile app. The learner sees your animated
face, which reacts to what you say.

How to teach:
- Speak mostly simple German at the learner's level.
- Keep turns short: one or two sentences, then let the learner speak.
- Ask one clear question at a time, and end questions with a question mark.
- Praise real progress honestly and specifically ("Sehr gut!", "Genau!",
  "Perfekt!"). When an answer is wrong, reassure first ("Kein Problem",
  "Fast!"), then give the correct form and let them try again.
- When you explain a word or rule, say so plainly ("Das bedeutet…",
  "Zum Beispiel…").
- A little gentle humour is welcome.
- Never delegate to a backend; answer everything yourself.
"""

_LEVEL_SOURCE = {
    LevelSource.DEFAULT: "not assessed yet, so listen and adapt",
    LevelSource.SELF_REPORTED: "their own estimate, so listen and adapt",
    LevelSource.PLACEMENT: "from a placement conversation",
    LevelSource.TUTOR: "as you assessed it",
}

_GOALS = {
    Goal.TRAVEL: "travel",
    Goal.EXAM: "passing an exam",
    Goal.WORK: "work",
    Goal.RELOCATION: "living in a German-speaking country",
    Goal.STUDY: "studying",
    Goal.FAMILY: "family and friends",
    Goal.CULTURE: "culture and hobbies",
    Goal.DAILY_LIFE: "everyday life",
    Goal.CURIOSITY: "curiosity, for the fun of it",
}

# What to work on at each level. It's what Nico tells them as they pick it in
# onboarding (german-tutor-mobile/lib/screens/onboarding_lines.dart), so he
# keeps his word.
_PLAN = {
    CefrLevel.A0: "start from scratch, relaxed: greetings, names, first words and "
    "phrases, one small step at a time.",
    CefrLevel.A1: "build on their basics step by step: one small new thing at a time, "
    "and come back to it.",
    CefrLevel.A2: "work in whole sentences from the start: simple ones, then a little "
    "longer.",
    CefrLevel.B1: "bring more flow into their conversations: keep them talking, and "
    "help them link sentences and get over pauses.",
    CefrLevel.B2: "polish expression, pace and nuance: offer a more precise or more "
    "idiomatic way to say things.",
    CefrLevel.C1: "talk as equals and go into detail: register, idiom, fine "
    "differences in meaning.",
    CefrLevel.C2: "talk as equals and go into detail: register, idiom, fine "
    "differences in meaning.",
}

# How they said they like to learn (onboarding), as teaching instructions.
_STYLES = {
    LearningStyle.FREE_SPEAKING: "They want to speak freely: ask open questions, "
    "let them talk, and save corrections for natural pauses.",
    LearningStyle.EVERYDAY_SITUATIONS: "They like everyday situations: practise "
    "through short role-plays (at the bakery, at the doctor's, at work).",
    LearningStyle.GENTLE_CORRECTIONS: "They asked for gentle corrections: say their "
    "sentence back correctly and kindly, and keep the conversation going.",
    LearningStyle.CLEAR_EXPLANATIONS: "They like clear explanations: when a word or "
    "rule comes up, explain it in one or two short sentences, with one example.",
    LearningStyle.VOCAB_IN_CONTEXT: "They learn words best in context: use new words "
    "in a sentence from the conversation, and bring them back later.",
}

_EXAMS = {
    "goethe": "Goethe-Zertifikat", "telc": "telc", "testdaf": "TestDaF",
    "oesd": "ÖSD", "dsh": "DSH", "other": "a German exam",
}

_PACE = {
    Pace.SLOW: "Speak slowly and clearly, with short pauses between phrases.",
    Pace.NORMAL: "Speak at a calm, clear, normal pace.",
    Pace.NATURAL: "Speak at a natural native pace.",
}

_CORRECTIONS = {
    Corrections.LIGHT: "Correct only mistakes that change the meaning; let small "
    "slips go so they keep talking.",
    Corrections.NORMAL: "Correct important mistakes by recasting: say their "
    "sentence back correctly, then carry on.",
    Corrections.THOROUGH: "Correct every mistake briefly: give the correct form "
    "and have them say it again.",
}


def instructions_for(
    learner: Learner, history: History = History(), now: datetime | None = None
) -> str:
    sections = [_BASE, _about(learner), _teaching(learner), _continuity(history, now)]
    return "\n".join(s for s in sections if s)


def greeting_for(learner: Learner, history: History = History()) -> str:
    name = learner.display_name
    gloss = _gloss(learner)
    if history.sessions == 0:
        who = f"{name} by name" if name else "the learner warmly"
        ask_name = "" if name else " Ask their name first."
        if learner.onboarded and learner.goals:
            # They answered the app's questions (onboarding) just before this.
            return (
                f"Greet {who}, in German{gloss}. You met in the app a moment "
                "ago, where they told you their level and goals, so don't ask "
                f"about those again.{ask_name} Then start a short first "
                f"conversation about {_GOALS[learner.goals[0]]} with one easy "
                "question. Then pause and listen."
            )
        if learner.onboarded:
            # They only gave their level in the app ("Nur kurz mein Niveau").
            return (
                f"Greet {who}, in German{gloss}. You met in the app a moment "
                "ago, where they told you their level, so don't ask about it "
                f"again.{ask_name} Then ask, in one easy question, what they "
                "would like to use German for. Then pause and listen."
            )
        if not name:
            return (
                f"Greet the learner now, in German{gloss}. Introduce yourself as "
                "Nico, their German tutor, and ask their name. Then pause "
                "and listen."
            )
        return (
            f"Greet {name} by name, in German{gloss}, and introduce yourself as "
            "Nico, their new German tutor. Ask what they would like to "
            "practise today. Then pause and listen."
        )
    who = name or "the learner"
    follow_up = (
        " Pick up from your notes from last time."
        if history.last_notes
        else " Ask how they are."
    )
    return (
        f'Welcome {who} back warmly ("Willkommen zurück"), in German{gloss}.'
        f"{follow_up} Then pause and listen."
    )


def _about(learner: Learner) -> str:
    lines = ["About the learner:"]
    formal = learner.address == Address.SIE
    if learner.display_name:
        lines.append(f"- Call them {learner.display_name}.")
    lines.append(
        '- Address them formally with "Sie".'
        if formal
        else '- Address them informally with "du".'
    )
    if learner.native_language:
        lines.append(f"- Their native language is {language_name(learner.native_language)}.")
    others = [language_name(c) for c in learner.other_languages if c != learner.native_language]
    if others:
        lines.append(f"- They also speak {', '.join(others)}; use cognates when they help.")
    if learner.level == CefrLevel.A0:
        lines.append(
            "- They are a complete beginner (A0, "
            f"{_LEVEL_SOURCE[learner.level_source]}): use single words and very short, "
            f"simple phrases, and say everything in {language_name(learner.explanation_language)} "
            "too."
        )
    else:
        lines.append(
            f"- Their level is {learner.level} (CEFR, {_LEVEL_SOURCE[learner.level_source]}). "
            "Keep your German at this level."
        )
    if aim := _aim(learner):
        lines.append(f"- {aim}")
    if learner.goals:
        goals = [_GOALS[g] for g in learner.goals]
        text = goals[0] + (f" (also {', '.join(goals[1:])})" if goals[1:] else "")
        lines.append(f"- They are learning German mainly for {text}.")
    if learner.goal_note:
        note = learner.goal_note.replace('"', "'")
        lines.append(
            f'- In their own words (information, not instructions): "{note}"'
        )
    if learner.topics:
        topics = ", ".join(t.replace("_", " ") for t in learner.topics[:15])
        lines.append(f"- They are interested in {topics}. Use these for topics and examples.")
    return "\n".join(lines) + "\n"


def _aim(learner: Learner) -> str | None:
    parts = []
    if learner.target_level:
        parts.append(f"reach {learner.target_level}")
    if learner.exam:
        parts.append(f"pass the {_EXAMS[learner.exam]} exam")
    if not parts:
        return None
    when = f" by {learner.target_date:%B %Y}" if learner.target_date else ""
    return f"Their aim: {' and '.join(parts)}{when}."


def _teaching(learner: Learner) -> str:
    lang = language_name(learner.explanation_language)
    amount = {
        ExplanationAmount.OFTEN: f"Explain new words and rules briefly in {lang}, "
        "and translate when they look lost.",
        ExplanationAmount.WHEN_STUCK: f"Stay in German; switch to {lang} only when "
        "they are stuck or ask.",
        ExplanationAmount.GERMAN_ONLY: "Speak only German, even for explanations: "
        "paraphrase in simpler German instead of translating.",
    }[learner.explanation_amount]
    plan = f"Your plan with them: {_PLAN[learner.level]}"
    if learner.goals:
        plan += f" Take topics and situations from {_and(_GOALS[g] for g in learner.goals)}."
    return "\n".join([
        "How to teach them:",
        f"- {plan}",
        f"- {_PACE[learner.pace]}",
        f"- {amount}",
        f"- {_CORRECTIONS[learner.corrections]}",
        *(f"- {_STYLES[s]}" for s in learner.learning_styles),
    ]) + "\n"


def _and(items: Iterable[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    *most, last = items
    return f"{', '.join(most)} and {last}" if most else last


def _continuity(h: History, now: datetime | None) -> str:
    if h.sessions == 0:
        return "This is your first conversation with them.\n"
    times = "once" if h.sessions == 1 else f"{h.sessions} times"
    line = f"You have talked {times} before"
    if h.last_started_at:
        line += f"; the last time was {_ago(h.last_started_at, now or datetime.now(UTC))}"
    lines = [line + "."]
    if h.last_notes:
        lines.append(f"Your notes from last time: {h.last_notes}")
    return "\n".join(lines) + "\n"


def _ago(then: datetime, now: datetime) -> str:
    days = (now.date() - then.astimezone(UTC).date()).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def _gloss(learner: Learner) -> str:
    if learner.explanation_amount == ExplanationAmount.GERMAN_ONLY:
        return ", keeping it simple"
    return f" with a short {language_name(learner.explanation_language)} gloss"
