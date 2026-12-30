"""The sentence a new word is remembered by (app/notebook/example.py). Invented talks."""

import pytest

from app.brain.memory import WordMemory
from app.notebook.clean import Line
from app.notebook.example import place_of, sentence_with


def lines(*said: str) -> list[Line]:
    """"T: …" is the tutor's, "L: …" the learner's."""
    who = {"T": "tutor", "L": "learner"}
    return [Line((i,), who[x[0]], x[3:]) for i, x in enumerate(said)]


OVEN = WordMemory("Ofen", "noun", "der", "oven")
SWEET = WordMemory("süß", "adj", None, "sweet")
SWIM = WordMemory("schwimmen", "verb", None, "to swim")


@pytest.mark.parametrize("word, talk, best", [
    # What the tutor gave as an example; without the words that announce it.
    (SWEET, ("L: Was heißt süß?", "T: Süß heißt sweet. Zum Beispiel: Honig ist süß.",
             "L: Der Honig ist sehr süß."), "Honig ist süß."),
    # A sentence that uses it, not one about the word.
    (OVEN, ("T: „Oven“ heißt auf Deutsch „Ofen“.", "T: Magst du einen Satz mit „Ofen“ sagen?",
            "L: Die Pizza ist im Ofen."), "Die Pizza ist im Ofen."),
    # Any form of it, and a sentence before a question.
    (SWIM, ("T: Schwimmst du gern im See?", "L: Ja, ich bin gestern geschwommen."),
     "Ich bin gestern geschwommen."),
    (SWIM, ("T: Schwimmst du gern im See?", "L: Nein."), "Schwimmst du gern im See?"),
    # What it means comes last, but before nothing.
    (SWEET, ("T: Süß heißt nicht salzig.",), "Süß heißt nicht salzig."),
    # Too short, too long, never said.
    (OVEN, ("T: Der Ofen!", "L: Ja."), None),
    (OVEN, ("T: Und dann stellst du die Pizza, den Käse, die Tomaten und auch noch das Brot "
            "ganz einfach zusammen in den Ofen.",), None),
    (OVEN, ("T: Die Pizza ist fertig.",), None),
    # Only spoken about.
    (OVEN, ("T: Das Wort Ofen ist schön.", "T: Ich habe den Ofen notiert."), None),
    # Something to do with it, and no example of it.
    (OVEN, ("T: Kannst du einen kurzen Satz mit Ofen sagen?", "T: Sag bitte: der Ofen."), None),
])
def test_the_sentence_that_helps_most(word, talk, best):
    assert sentence_with(word, lines(*talk)) == best


def test_the_nearest_one_wins():
    talk = lines("T: Im Ofen ist Brot.", "L: Gut.", "T: Und was noch?", "L: Hm.",
                 "T: Im Ofen ist Kuchen.")
    assert sentence_with(OVEN, talk, near=1) == "Im Ofen ist Brot."
    assert sentence_with(OVEN, talk, near=4) == "Im Ofen ist Kuchen."


def test_a_mistake_is_no_example():
    talk = lines("L: Ich habe der Ofen gekauft.", "L: Der Ofen ist neu.")
    assert sentence_with(OVEN, talk) == "Der Ofen ist neu."
    assert sentence_with(OVEN, talk[:1], wrong=["der Ofen gekauft"]) is None


def test_a_word_is_looked_up_where_it_is_said():
    """Not where the learner asked for it in English; the nearest place, if it came up twice."""
    talk = lines("T: Ist der Ofen heiß?", "L: Ja.", "L: Wie sagt man oven?",
                 "T: Oven heißt Ofen.", "L: Der Kuchen ist im Ofen.")
    assert place_of(OVEN, talk, near=2) == 3
    assert place_of(OVEN, talk) == 0
    # A line that others have become part of is as near as the nearest of them.
    joined = [Line((0,), "tutor", "Ein Ofen."), Line((1, 2, 3), "learner", "Mein Ofen.")]
    assert place_of(OVEN, joined, near=3) == 1
    assert place_of(SWIM, talk, near=2) is None
