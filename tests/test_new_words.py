"""Which words of a talk are new to the learner (app/brain/new_words.py): those get a
card and a place in the vocabulary, whatever the model lists."""

import asyncio
import json
from uuid import uuid4

import pytest

from app.brain.analyzer import ExchangeAnalysis, WordOut
from app.brain.memory import LearnerMemory, WordMemory
from app.brain.new_words import how_new, uses
from app.brain.repository import InMemoryMemories
from app.brain.session import AnalysisTiming, LiveSessionBrain
from app.brain.table import Rules, WordLooked, WordSpotter
from app.learners.schemas import CefrLevel, History, Learner
from app.sessions.transcript import Turn
from tests.conftest import FakeTextModel, settings

MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A1, native_language="en")


def talk(*said: str) -> list[Turn]:
    """"N: ..." is the tutor, "M: ..." the learner."""
    return [Turn(i, "tutor" if x[0] == "N" else "learner", x[3:]) for i, x in enumerate(said)]


def noun(lemma: str, article: str = "die", gloss: str = "thing") -> WordMemory:
    return WordMemory(lemma, "noun", article, gloss)


def verb(lemma: str) -> WordMemory:
    return WordMemory(lemma, "verb", None, "to do")


HELLO = "N: Hallo Mia, schön, dass du da bist. Was machst du gern?"


# ---- What is new --------------------------------------------------------------------------

@pytest.mark.parametrize(("said", "word"), [
    # They have said it themselves.
    (("M: Ich koche gern Suppe.", "N: Ah, Suppe! Welche?"), noun("Suppe")),
    (("M: Ich koche zwei Suppen.", "N: Ah, „die Suppe“ ist lecker."), noun("Suppe")),
    (("M: Heute ist Ostern. Was macht man da?", "N: Man sucht Eier."), noun("Ostern", None)),
    # The tutor has only used it before they did.
    (("M: Ich lese gern.", "N: Schön. Was liest du?"), WordMemory("gern", "adverb", None, "gladly")),
    (("M: Bücher.", "N: Kennst du schon den Krimi?", "M: Ja, ich kenne den Krimi.", "N: Toll."),
     noun("Krimi", "der")),
    # What one does with a word isn't one.
    (("M: Kannst du das Wort speichern?", "N: Ja, gern."), verb("speichern")),
    (("M: Kannst du das Wort speichern?", "N: Ja, gern."), noun("Wort", "das")),
])
def test_what_they_could_say_already_is_not_new(said, word):
    assert how_new(word, talk(HELLO, *said)) is None


@pytest.mark.parametrize(("said", "word", "how"), [
    # They ask what it means, after saying it themselves or not.
    (("M: Die Suppe ist scharf. Was heißt „scharf“?", "N: Scharf ist wie Chili."),
     WordMemory("scharf", "adjective", None, "spicy"), "asked"),
    (("M: Ich kenne das Wort Miete nicht.", "N: Das zahlt man für die Wohnung."),
     noun("Miete"), "asked"),
    # They ask for the German word.
    (("M: Wie sagt man spoon auf Deutsch?", "N: Das heißt „Löffel“."),
     noun("Löffel", "der"), "asked"),
    (("M: Wie sagt man spoon auf Deutsch?", "N: \"Spoon\" heißt auf Deutsch „Löffel“."),
     noun("Löffel", "der"), "asked"),
    # They have the word, and ask what that is.
    (("M: Da steht ein Notenständer.", "N: Ja.", "M: Und der Notenständer, was ist das?",
      "N: Ein Notenständer ist ein Ding für Noten."), noun("Notenständer", "der"), "asked"),
    # The tutor explains it, and then they use it.
    (("M: Ich koche.", "N: Die Suppe kommt in „den Topf“.", "M: Der Topf ist groß.", "N: Gut."),
     noun("Topf", "der"), "taught"),
    (("M: Ich koche.", "N: In einen Topf, a pot.", "M: Der Topf ist groß.", "N: Gut."),
     noun("Topf", "der", "pot"), "taught"),
    # They have never said it.
    (("M: Ich koche.", "N: Schön! Rührst du die Suppe um?"), verb("umrühren"), "taught"),
])
def test_what_is_new(said, word, how):
    assert how_new(word, talk(HELLO, *said)) == how


def test_a_greeting_at_the_start_is_no_new_word():
    hallo = WordMemory("Hallo", "other", None, "hello")
    for opening in (HELLO, "N: „Hallo“ heißt hello. Wie heißt du?"):
        assert how_new(hallo, talk(opening, "M: Ich heiße Mia.", "N: Hallo Mia!")) is None
    assert how_new(hallo, talk(HELLO, "M: Was bedeutet Hallo?", "N: Hello.")) == "asked"
    moin = WordMemory("Moin", "other", None, "hello")
    assert how_new(moin, talk(HELLO, "M: Und in Hamburg?", "N: Dort sagt man „Moin“.")) == "taught"
    assert how_new(WordMemory("Tschüss", "other", None, "bye"),
                   talk(HELLO, "M: Ich muss los.", "N: Tschüss, Mia!")) is None


# ---- The same word in another form --------------------------------------------------------

@pytest.mark.parametrize(("word", "text"), [
    (noun("Kuchen", "der"), "Ich mag Kuchen."), (noun("Kuchen", "der"), "Der Rand des Kuchens."),
    (noun("Baum", "der"), "Da sind viele Bäume."), (noun("Haus", "das"), "In den Häusern"),
    (noun("Frau"), "zwei Frauen"), (noun("Auto", "das"), "Autos"), (noun("Tag", "der"), "Tage"),
    (noun("Firma"), "Meine Firmen"), (noun("Lehrerin"), "Die Lehrerinnen"),
    (noun("Bus", "der"), "mit Bussen"), (noun("Fluss", "der"), "Flüsse"),
    (verb("backen"), "Ich backe gern."), (verb("backen"), "du bäckst"),
    (verb("backen"), "Ich habe gebacken."), (verb("arbeiten"), "Sie arbeitet und arbeitete."),
    (verb("fahren"), "Er fährt."), (verb("sammeln"), "Ich sammle Karten."),
    (verb("essen"), "Er isst Brot."), (verb("sprechen"), "Du sprichst schnell."),
    (verb("sprechen"), "Wir haben gesprochen."), (verb("gehen"), "Ich ging."),
    (verb("aufstehen"), "Ich stehe um sieben auf."), (verb("aufstehen"), "Ich bin aufgestanden."),
    (verb("einkaufen"), "Ich kaufe heute ein."), (verb("einkaufen"), "Ich habe eingekauft."),
    (WordMemory("süß", "adjective"), "Der süße Tee."), (WordMemory("groß", "adjective"), "größer"),
    (WordMemory("zum Beispiel", "phrase"), "Zum Beispiel Tee."),
    (WordMemory("Zeit haben", "phrase"), "Ich will Zeit haben."),
])
def test_a_form_of_the_word_counts_as_the_word(word, text):
    assert uses(text, word)


@pytest.mark.parametrize(("word", "text"), [
    (noun("Küche"), "Der Kuchen."), (noun("Kuchen", "der"), "Die Küche."),
    (noun("Lehrer", "der"), "Ich will lehren."), (noun("Spickzettel", "der"), "Spicken"),
    (verb("spicken"), "Ein Spickzettel."), (noun("Schule"), "Ein Schüler."),
    (noun("Backofen", "der"), "Der Ofen."), (noun("Ofen", "der"), "Ist es offen?"),
    (verb("aufstehen"), "Ich stehe hier."), (verb("einkaufen"), "Ich kaufe Brot."),
    (WordMemory("süß", "adjective"), "Süßigkeiten"), (noun("Bahn"), "Bahnhof"),
    (WordMemory("zum Beispiel", "phrase"), "Das Beispiel ist gut."), (verb("sein"), "seine"),
])
def test_another_word_does_not(word, text):
    assert not uses(text, word)


# ---- The rules of asking ---------------------------------------------------------------------

@pytest.mark.parametrize("said", [
    "Kannst du das Wort speichern?", "Ich möchte das Wort lernen.", "Das Wort bitte noch einmal.",
    "Kannst du das Wort wiederholen, bitte?"])
def test_to_do_something_with_a_word_is_no_question_about_one(said):
    assert Rules().asked(said) == []


@pytest.mark.parametrize(("said", "word"), [
    ("Ich verstehe das Wort süß nicht.", "süß"), ("Was meint das Wort Miete?", "Miete"),
    ("Ich kenne das Wort „kochen“ nicht.", "kochen")])
def test_a_word_they_name_is(said, word):
    assert [h.word for h in Rules().asked(said)] == [word]


# ---- In a call -----------------------------------------------------------------------------------

def a_call(*said: str, words: list[WordOut] | None, spotter: WordSpotter | None = None,
           looked: WordLooked | None = None):
    """Plays the talk through a real brain; the model lists `words` for each exchange (None:
    it never answers). The cards, the findings that are kept, and today's words."""
    async def go():
        cards: list[dict] = []
        model = FakeTextModel()
        listed = ExchangeAnalysis(mistakes=[], got_right=[], words=words or [], level="at",
                                  asr_doubt=False)

        def answer(given: str):
            if given.startswith("WORD:"):
                return looked
            if words is None:
                raise TimeoutError
            return listed

        for _ in range(6):
            model.reply(answer)
        repo = InMemoryMemories()

        async def send(event): ...

        async def send_app(event):
            if event["type"] == "tutor.word":
                cards.append(event)

        b = LiveSessionBrain(
            learner=MIA, history=History(), memory=LearnerMemory(), session_id=uuid4(),
            repo=repo, model=model, settings=settings(),
            analysis=AnalysisTiming(tick=0.01, reply_wait=0.05, backchannel_wait=0.1,
                                    flush_every=0.02),
            parts=[spotter] if spotter else [])
        b.attach(send, send_app, lambda text: None)
        for turn in talk(*said):
            kind = "output" if turn.speaker == "tutor" else "input"
            b.observe(json.dumps({"type": f"session.{kind}_transcript.delta",
                                  "delta": turn.text}))
            for _ in range(4):
                await asyncio.sleep(0.02)
                b.observe('{"type":"session.output_audio.delta","delta":""}')
        await asyncio.sleep(0.1)
        await b.detach()
        kept = [f.payload["lemma"] for fs in repo.findings.values() for f in fs
                if f.kind == "word"]
        return cards, kept, [w.lemma for w in b.today.words]

    return asyncio.run(asyncio.wait_for(go(), 10))


def out(lemma: str, article: str | None = "die", pos: str = "noun", source: str = "asked"):
    return WordOut(lemma=lemma, pos=pos, article=article, gloss="thing", source=source)


def test_only_new_words_get_a_card_and_are_kept():
    cards, kept, today = a_call(
        HELLO, "M: Ich koche heute eine Suppe.", "N: Lecker! Kommt sie in „den Topf“?",
        words=[out("Suppe"), out("Topf", "der"), out("Hallo", None, "other")])
    assert [(c["lemma"], c["source"]) for c in cards] == [("Topf", "taught")]
    assert kept == ["Topf"] and today == ["Topf"]


@pytest.mark.parametrize(("said", "how"), [
    (("M: Ich koche heute Suppe.", "N: „Die Suppe“, genau. Und sonst?"), None),
    (("M: Ich koche heute.", "N: „Die Suppe“, genau. Und sonst?"), "taught"),
    (("M: Ich koche Suppe.", "N: „Die Suppe“, genau.", "M: Was bedeutet Suppe?", "N: Soup."),
     "asked"),
    (("M: Ich koche Suppe.", "N: Gut.", "M: Wie sagt man broth auf Deutsch?",
      "N: Auch einfach „die Suppe“, glaube ich."), "asked"),
])
def test_the_quick_card_goes_by_the_same_rule(said, how):
    soup = WordLooked(is_german_word=True, lemma="Suppe", article="die", pos="noun",
                      gloss="soup")
    cards, _, _ = a_call(HELLO, *said, words=[], spotter=WordSpotter(settled=0.01), looked=soup)
    assert [c["source"] for c in cards] == ([how] if how else [])


SOUP = WordLooked(is_german_word=True, lemma="Suppe", article="die", pos="noun", gloss="soup")


@pytest.mark.parametrize(("card", "listed"), [
    (("ohne", "other"), ("ohne Milch", "phrase")), (("ohne Milch", "phrase"), ("Milch", "noun")),
    (("ohne Milch", "phrase"), ("ohne", "other"))])
def test_one_question_makes_one_card(card, listed):
    looked = WordLooked(is_german_word=True, lemma=card[0], article=None, pos=card[1],
                        gloss="without")
    cards, kept, _ = a_call(
        HELLO, "M: Was bedeutet ohne Milch?", "N: „Ohne Milch“ heißt: keine Milch im Kaffee.",
        words=[out(listed[0], None, listed[1])], spotter=WordSpotter(settled=0.01), looked=looked)
    assert [c["lemma"] for c in cards] == [card[0]] == kept


@pytest.mark.parametrize("words", [
    [],  # the model forgets it
    [out("Suppe", None, "other", "taught")],  # or lists it as well, a little otherwise
    None])  # or never answers before the call is over
def test_a_word_that_had_its_card_is_kept_once_whatever_the_model_lists(words):
    cards, kept, today = a_call(
        HELLO, "M: Ich koche heute für meine Kinder.", "N: Lecker! „Die Suppe“ ist einfach.",
        "M: Ja, das ist eine gute Idee.", "N: Schön! Und danach?", words=words,
        spotter=WordSpotter(settled=0.01), looked=SOUP)
    assert [c["lemma"] for c in cards] == ["Suppe"]
    assert kept == ["Suppe"] and today == ["Suppe"]
