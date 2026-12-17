"""How a unit's Sprechzeit went (the course, phase 3): which of the unit's
three phrases the learner used, by plain text matching on what they said
(as the notebook's marks match a correction's words, app/notebook/marks.py),
and whether the call counts as done.

A phrase counts when its words come in its order in what the learner said,
with at most two other words between two of them ("Ich hätte gerne vier
Brötchen" uses "Ich hätte gern …"). Words are compared folded: case, ß/ss,
the kind of apostrophe, and an -e at the end of a longer word ("gerne",
"gern") don't matter. An ellipsis is the place the learner fills in.

The Sprechzeit is done after at least a minute with three or more turns of
the learner's, whatever they said: it is practice, not a test."""

from app.notebook.marks import words
from app.topics.schemas import Mission

MIN_SECONDS = 60
MIN_TURNS = 3
_GAP = 2  # other words allowed between two of a phrase's


def fold(word: str) -> str:
    w = word.casefold().replace("ß", "ss")
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def phrase_words(text: str) -> list[str]:
    return [fold(w) for w, _, _ in words(text)]


def uses(phrase: str, said: list[str]) -> bool:
    """Whether the learner's words `said` (folded) use `phrase`."""
    wanted = phrase_words(phrase)
    if not wanted:
        return False
    for start, w in enumerate(said):
        if w != wanted[0]:
            continue
        at, ok = start, True
        for next_word in wanted[1:]:
            window = said[at + 1:at + 2 + _GAP]
            if next_word not in window:
                ok = False
                break
            at = at + 1 + window.index(next_word)
        if ok:
            return True
    return False


def result_of(mission: Mission, learner_turns: list[str], seconds: float) -> dict:
    """What is stored with the call (`tutor_sessions.mission_result`) and
    shown on the app's recap card."""
    said = [fold(w) for turn in learner_turns for w, _, _ in words(turn)]
    turns = sum(1 for t in learner_turns if t.strip())
    return {
        "used": [p.de for p in mission.phrases if uses(p.de, said)],
        "turns": turns,
        "seconds": int(seconds),
        "done": seconds >= MIN_SECONDS and turns >= MIN_TURNS,
    }
