"""The sentence of a talk that a new word is remembered by: "Der Kuchen ist im Backofen."

By rules alone, from the lines the page shows (app/notebook/clean.py): nothing stands there
that wasn't said. Best is what the tutor gave as an example, then a short sentence that uses
the word, his before theirs, near the place where it came up. A sentence that says what the
word means comes last. One that only speaks about it ("Sagst du auch „Ofen“?") never does,
nor one that gives them something to do with it ("Mach bitte einen Satz mit Ofen")."""

import re
from collections.abc import Collection, Sequence

from app.brain.memory import WordMemory
from app.brain.new_words import uses
from app.notebook.clean import Line, finds
from app.notebook.sentences import WORD, capital, is_question, sentences

SHORT, LONG = 3, 14  # words
_EXAMPLE = re.compile(r"^(?:(?:und|also|ja|okay|genau)[,:]? )?zum beispiel[:,]? ", re.IGNORECASE)
_LEAD_IN = re.compile(r"^(?:ja|nein|genau|perfekt|super|schön|toll|gut|prima|klasse|okay|ah|oh|"
                      r"also|na|ach)[,:!] ", re.IGNORECASE)
_MEANS = re.compile(r"\b(?:heißt|bedeutet|heißen|bedeuten|nennt man|sagt man)\b", re.IGNORECASE)
_ABOUT_IT = re.compile(r"\b(?:wort|wörter|auf (?:deutsch|englisch)|means?|german|english|"
                       r"gespeichert|notiert|notizbuch|wortschatz)\b", re.IGNORECASE)
_A_TASK = re.compile(r"\b(?:satz|sätze)\b|\bsag(?:e|en sie)?(?: \w+){0,2}:", re.IGNORECASE)
_QUOTED = re.compile(r"[„“”\"»«‚‘][^„“”\"»«‚‘]*[„“”\"»«‚‘]?")


def sentence_with(word: WordMemory, lines: Sequence[Line], near: int | None = None,
                  wrong: Collection[str] = ()) -> str | None:
    """The best sentence with `word`; None: there is none to learn from. `near`: the line
    where it came up. `wrong`: what the learner said that was corrected."""
    found = [(_rank(said, line, near), said) for line in lines if uses(line.text, word)
             for said in sentences(line.text) if _is_good(said, word)
             and not (line.speaker == "learner" and any(finds(w, said) for w in wrong if w))]
    if not found:
        return None
    best = min(found, key=lambda x: x[0])[1]
    return capital(_LEAD_IN.sub("", _EXAMPLE.sub("", best)))


def place_of(word: WordMemory, lines: Sequence[Line], near: int | None = None) -> int | None:
    """The number of the line to look at for `word`: the nearest to where it came up (`near`)
    that has it, or the first. None: no line has it."""
    there = [x for x in lines if uses(x.text, word)]
    if not there:
        return None
    if near is None:
        return there[0].seq
    return min(there, key=lambda x: min(abs(q - near) for q in x.seqs)).seq


def _is_good(said: str, word: WordMemory) -> bool:
    return (SHORT <= len(WORD.findall(said)) <= LONG and _ABOUT_IT.search(said) is None
            and _A_TASK.search(said) is None and uses(_QUOTED.sub(" ", said), word))


def _rank(said: str, line: Line, near: int | None) -> tuple[int, ...]:
    return (_MEANS.search(said) is not None, said.endswith("?") or is_question(said),
            _EXAMPLE.match(said) is None, line.speaker == "learner",
            0 if near is None else abs(line.seq - near), len(said))
