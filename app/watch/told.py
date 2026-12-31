"""Which of our own texts this is: every note, order and answer that the app gives the
tutor, by its words.

The code that sends one doesn't have to say so, and a call of last week can be read the
same way. The texts are ours, so they can be told apart; tests/test_watch_told.py writes
each with the code that sends it and looks whether it is still known here."""

import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Told:
    kind: str
    title: str  # for the page; {tutor} is the tutor's name
    detail: str = ""  # what it is about, taken from the text


@dataclass(frozen=True)
class _Kind:
    kind: str
    pattern: re.Pattern[str]
    title: str
    detail: Callable[[re.Match[str]], str] = lambda m: ""


def _is(kind: str, pattern: str, title: str,
        detail: Callable[[re.Match[str]], str] = lambda m: "") -> _Kind:
    return _Kind(kind, re.compile(pattern, re.DOTALL), title, detail)


_KINDS = (
    # The end of the call (app/live/guard.py).
    _is("wind_down", r"^About half a minute is left\.",
        "Secret note: the time is nearly up, say goodbye"),
    _is("close_now", r"^The time is up in a few seconds",
        "Told {tutor} to say goodbye now"),
    _is("offer_call", r"^About (?:two minutes are|a minute is) left\..*your next call yet",
        "Secret note: offer the next call"),
    _is("easier", r"^The learner is looking for words\.",
        "Told {tutor} to make the question easier"),
    _is("idle", r"^The learner has said nothing for a while",
        "Told {tutor} to ask whether you are still there"),
    _is("answer_them", r"^The learner has finished and is waiting for you",
        "Reminded {tutor} to answer you"),
    _is("begin", r"^You haven't said anything yet, and the learner is waiting",
        "Told {tutor} to begin"),
    # A rehearsal's surprise and its own end (app/appointments/script.py).
    _is("surprise", r"^Now something comes in between",
        "Secret note: now something unexpected comes in between, for the third round"),
    _is("scene_ends", r"^The learner has now said all three",
        "Secret note: all three sentences are said, bring the scene to its end"),
    _is("step_out", r"^The scene is over", "Told {tutor} to step out of the role and say goodbye"),
    # The relay (app/live/relay.py).
    _is("interrupted", r"^The learner (?:tapped to stop|interrupted) you\.", "You tapped: told {tutor} to stop"),
    _is("back", r"^The learner's connection was gone for about (\d+) seconds",
        "Told {tutor} that you are back", lambda m: f"away for about {m[1]} s"),
    # Reminders (app/brain/reminder.py).
    _is("exam", r"^You haven't mentioned the learner's exam yet",
        "Secret note: ask about the exam"),
    _is("offer_call", r"^The learner is about to say goodbye, and you haven't offered",
        "Secret note: offer the next call"),
    # Check-ins (app/brain/check_in.py).
    _is("use_word", r"Earlier in this talk .+? met the word '(.+?)'",
        "Secret note: let them use a new word", lambda m: m[1]),
    _is("use_rule", r"Earlier in this talk .+? said '(.+?)' for '(.+?)'",
        "Secret note: ask something that needs this rule again", lambda m: f"{m[1]} → {m[2]}"),
    _is("short", r"Your last turns were long\.", "Secret note: keep it shorter"),
    # The coach (app/brain/coach.py).
    _is("mistake", r"^Background note for you only; do not mention it\. .+? "
        r"got this wrong: (.+?)(?: \('(.+?)' → '(.+?)'\))?\. When it comes up again",
        "Secret note: a mistake to come back to",
        lambda m: f"{m[2]} → {m[3]}" if m[2] else m[1]),
    _is("mistake", r"^Background note for you only; do not mention it\. .+? "
        r"often gets this wrong: (.+?)\. (?:Today|The next time)",
        "Secret note: a mistake to come back to", lambda m: m[1]),
    _is("level_down", r"^Background note for you only: .+? finds (\w\d) hard today",
        "Secret note: make it easier"),
    _is("level_up", r"^Background note for you only: .+?(?:speaks above|too easy for them|"
        r"copes easily)", "Secret note: make it harder"),
    # Help (app/brain/help.py).
    _is("say", r"^The learner is stuck and asked you to say an answer.*?<say>(.*?)</say>",
        "Asked {tutor} to say an answer for you", lambda m: m[1]),
    _is("slower", r"^The learner asked you to speak more slowly", "Told {tutor} to speak slowly"),
    _is("stay_slow", r"^The learner has asked you to speak more slowly",
        "Secret note: speak slowly until the end"),
    _is("stay_slow", r"^The learner has asked for slower German in this call and still needs it",
        "Secret note: still speak slowly"),
    _is("usual_pace", r"^The learner no longer needs you to speak that slowly",
        "Told {tutor} to speak at the usual speed"),
    _is("explain", r"^The learner didn't understand you and asked for an explanation",
        "Asked {tutor} to explain it"),
    # Answers to a lookup (app/brain/desk.py).
    _is("nothing", r"^There is nothing to look up for this", "There was nothing to look up"),
    _is("yourself", r"^(?:Answer the learner's last question yourself now|"
        r"Answer the learner's question yourself)", "Told {tutor} to answer without looking it up"),
    _is("no_records", r"^The learner's records can't be opened",
        "The records could not be opened"),
)

OTHER = Told("other", "Told {tutor} something")


def told(text: object) -> Told:
    if isinstance(text, str):
        for k in _KINDS:
            if m := k.pattern.search(text):
                return Told(k.kind, k.title, " ".join(k.detail(m).split())[:160])
    return OTHER
