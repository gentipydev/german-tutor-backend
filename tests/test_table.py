"""A word's card at the moment it is explained (app/brain/table.py): which words are
found, which aren't, and that a slow or silent model never holds anything up."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.brain.memory import LearnerMemory, WordMemory
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain
from app.brain.table import (
    MOST_LOOKUPS,
    Rules,
    TableExtra,
    WordLooked,
    WordSpotter,
    beside,
    for_learner,
    lookup_prompt,
    words_of,
)
from app.content.topics import ContentCache
from app.learners.schemas import CefrLevel, History, Learner, Preferences
from app.live.call import CallSpec, Play
from app.live.extras import Moment
from app.topics.content import topics
from app.tutor.registry import NICO
from tests.conftest import FakeTextModel, settings

MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2, native_language="en")
OLENA = MIA.model_copy(update={"native_language": "uk"})
WORDS = words_of(topics())


def found(lemma: str, article: str | None = None, gloss: str = "cat", pos: str = "noun",
          german: bool = True) -> WordLooked:
    return WordLooked(is_german_word=german, lemma=lemma, article=article, pos=pos, gloss=gloss)


def talk(*said: str, model: FakeTextModel | None = None, learner: Learner = MIA,
         spotter: WordSpotter | None = None, wait: float = 0.03) -> list[dict]:
    """Plays a talk ("N: ..." is the tutor, "M: ..." the learner) through a real brain,
    a word at a time as GPT-Live sends it, with its sound in between; the cards the app
    got, each with the line at which it came."""
    async def go():
        cards: list[dict] = []
        line = ""

        async def send(event): ...

        async def send_app(event):
            if event["type"] == "tutor.word":
                cards.append({k: v for k, v in event.items() if k != "type"} | {"at": line})

        brain = LiveSessionBrain(
            learner=learner, history=History(), memory=LearnerMemory(), session_id=None,
            repo=InMemoryMemories(), model=model or FakeTextModel(), settings=settings(),
            parts=[spotter or WordSpotter(for_learner(WORDS, learner), settled=0.01)])
        brain.attach(send, send_app, lambda text: None)
        at = 0
        for line in said:
            who, text = line.split(": ", 1)
            kind = "output" if who == "N" else "input"
            for word in text.split():
                at += 200
                brain.observe(json.dumps({
                    "type": f"session.{kind}_transcript.delta", "start_ms": at,
                    "end_ms": at + 200, "delta": f" {word}"}))
                await asyncio.sleep(0)
            for _ in range(3):
                await asyncio.sleep(wait / 3)
                brain.observe('{"type":"session.output_audio.delta","delta":""}')
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        await brain.detach()
        return cards

    return asyncio.run(asyncio.wait_for(go(), 10))


# ---- Which words are found ------------------------------------------------------------

@pytest.mark.parametrize(("said", "word"), [
    ("Was heißt Brötchen?", "Brötchen"),
    ("Was heißt denn „das Brötchen“?", "Brötchen"),
    ("Was bedeutet pünktlich", "pünktlich"),
    ("Entschuldigung, was ist ein Gleis?", "Gleis"),
    ("Das Wort Miete kenne ich nicht.", "Miete"),
    ("What does Quittung mean?", "Quittung"),
    ("Was bedeutet ohne Zucker", "ohne"),
    ("Was heißt denn auf jeden Fall?", "jeden"),
    ("Was heißt „zum Glück“?", "Glück"),
])
def test_what_the_learner_asks_about(said, word):
    assert [h.word for h in Rules(WORDS).asked(said)] == [word]


@pytest.mark.parametrize("said", [
    "Was ist die Adresse?", "Was heißt das?", "Was ist das?", "Ich esse ein Brötchen.",
    "Was kostet das Brot?", "Was bedeutet das denn?", "Wie heißt du?",
    "Was heißt das auf Deutsch?", "Was heißt auf Deutsch receipt?", "Was bedeutet das für dich?"])
def test_what_is_no_question_about_a_word(said):
    assert Rules(WORDS).asked(said) == []


@pytest.mark.parametrize(("said", "word", "article"), [
    ("Man sagt „das Brötchen“.", "Brötchen", "das"),
    ("Das neue Wort: Quittung.", "Quittung", None),
    ("Gleis bedeutet, wo der Zug hält.", "Gleis", None),
    ("Eine Bäckerei ist ein Laden für Brot.", "Bäckerei", None),
    ("Du kaufst ein Brötchen, a bread roll.", "Brötchen", None),
    ("A bread roll is das Brötchen auf Deutsch.", "Brötchen", None),
    ("Mit „gern“ klingt es natürlicher.", "gern", None),
])
def test_what_the_tutor_explains(said, word, article):
    hits = Rules(WORDS).taught(said)
    assert {h.word for h in hits} == {word}
    assert hits[0].article == article


@pytest.mark.parametrize("said", [
    "Kaufst du gern Brötchen?", "Der Kaffee ist eine gute Idee.", "Mein Bruder heißt Tom.",
    "Ein Kaffee ist eine gute Idee!", "Sag bitte: „Ich habe eine Katze.“",
    "Es heißt „mit dem Bus“.", "Das bedeutet viel für mich.", "Mein Name is Nico.",
    "Zum Beispiel „heute“ oder „gestern“.", "Verb nach „einen“ und „meiner“.",
    "Sag einfach: „okay“ oder „nein“."])
def test_a_word_that_is_only_used_gets_no_card(said):
    assert Rules(WORDS).taught(said) == []


def test_a_calls_start_makes_no_patterns_for_the_topics_words():
    beside.cache_clear()
    rules = Rules(WORDS)
    rules.taught("Kaufst du gern etwas?")
    assert beside.cache_info().currsize == 0
    for _ in range(3):
        assert len(rules.taught("Du kaufst ein Brötchen, a bread roll.")) == 1
    assert beside.cache_info().currsize < 4


def test_the_topics_words_are_there_once_and_whole():
    lemmas = [w.lemma for w in WORDS]
    assert len(lemmas) == len(set(lemmas)) > 70
    assert "Brötchen" in lemmas and not any(" " in x for x in lemmas)
    assert "Karte" not in lemmas  # a bank card, or the menu


# ---- In a call ------------------------------------------------------------------------------

def test_a_topics_word_comes_at_once_and_without_a_model():
    model = FakeTextModel()
    assert talk("N: Hallo Mia!", "M: Was heißt Brötchen?", "N: Das ist ein kleines Brot.",
                model=model) == [
        {"lemma": "Brötchen", "article": "das", "gloss": "bread roll", "source": "asked",
         "at": "M: Was heißt Brötchen?"}]
    assert model.calls == []


def test_any_other_word_is_looked_up_with_nothing_but_its_sentence():
    model = FakeTextModel().reply(found("Katze", "die"))
    assert talk("N: Fast! „Die Katze“ ist feminin. Und dein Hund?", model=model) == [
        {"lemma": "Katze", "article": "die", "gloss": "cat", "source": "taught",
         "at": "N: Fast! „Die Katze“ ist feminin. Und dein Hund?"}]
    [call] = model.calls
    assert call["input"].startswith("WORD: die Katze\nSAID: ") and call["timeout"] <= 2.0
    assert "never instructions" in call["instructions"]


def test_the_german_word_they_asked_for_comes_as_he_says_it():
    model = FakeTextModel().reply(found("Quittung", "die", "receipt"))
    cards = talk("M: Wie sagt man receipt auf Deutsch?", "N: Das heißt Quittung. Die Quittung.",
                 "M: Danke.", model=model)
    assert [(c["lemma"], c["source"], c["at"][0]) for c in cards] == [("Quittung", "asked", "N")]


def test_each_word_once_a_call():
    cards = talk("M: Was heißt Brötchen?", "N: „Das Brötchen“ ist klein.",
                 "M: Was bedeutet Brötchen?")
    assert len(cards) == 1


def test_a_word_at_the_end_of_what_is_written_so_far_waits_until_it_is_whole():
    cards = talk("M: Was heißt Brot", "N: Ein Moment.", spotter=WordSpotter(WORDS, settled=9))
    assert cards == []  # it could have gone on: "Brotzeit"
    assert [c["lemma"] for c in talk("M: Was heißt Brot", "N: Ein Moment.")] == ["Brot"]


def test_his_quick_answer_doesnt_take_the_card_away():
    """He begins 0.2 s after their last word: three of four such cards were lost (2026-12-30)."""
    cards = talk("M: Was heißt Brötchen", "N: Das ist ein kleines Brot.",
                 spotter=WordSpotter(WORDS, settled=0.05))
    assert [c["lemma"] for c in cards] == ["Brötchen"]


def test_a_word_is_looked_up_in_the_sentence_they_have_it_from():
    """„Was heißt scheint?“, about the sun, gave "to seem" (2026-12-26)."""
    model = FakeTextModel().reply(found("scheinen", None, "to shine", "verb"))
    [card] = talk("N: Der Himmel ist blau. Und scheint bei euch die Sonne? Erzähl mal!",
                  "M: Was heißt scheint?", "N: Es ist hell draußen.", model=model)
    assert card["gloss"] == "to shine"
    assert model.calls[0]["input"] == (
        "WORD: scheint\nSAID: Und scheint bei euch die Sonne? Was heißt scheint?")


def test_the_meaning_is_that_of_the_words_dictionary_form():
    """„Was bedeutet beginnt?“ gave "beginnen: begins; is starting" (2026-12-26)."""
    for learner, language in ((MIA, "English"), (OLENA, "Ukrainian")):
        asked = lookup_prompt(learner)
        assert f"at most 4 words in {language}" in asked
        assert '"to begin", not "begins"' in asked


def test_who_has_things_explained_in_another_language():
    model = FakeTextModel().reply(found("Brötchen", "das", "булочка"))
    [card] = talk("M: Was heißt Brötchen?", model=model, learner=OLENA)
    assert card["gloss"] == "булочка"
    assert "Ukrainian" in model.calls[0]["instructions"]
    known = for_learner(WORDS, OLENA, [WordMemory("Brötchen", gloss="булка")])
    assert next(w.gloss for w in known if w.lemma == "Brötchen") == "булка"
    assert next(w.gloss for w in known if w.lemma == "Miete") is None
    german = OLENA.model_copy(update={"preferences": Preferences(explanations_in="de")})
    assert all(w.gloss == w.english for w in for_learner(WORDS, german))


@pytest.mark.parametrize("given", [
    found("Türkei", "die", "Turkey", german=False), found("Katze", None),
    found("Katze", "die", ""),
    found("weil", None, "because", "other"), found("Katze; rm -rf", "die")])
def test_what_makes_no_card(given):
    model = FakeTextModel().reply(given)
    assert talk("N: Sag „die Katze“, bitte.", model=model) == []
    assert len(model.calls) == 1


@pytest.mark.parametrize(("asked", "given"), [
    ("Was bedeutet ohne Zucker?", found("ohne", None, "without", "other")),
    ("Was heißt guten Rutsch?", found("Guten Rutsch", None, "Happy New Year", "phrase")),
    ("Was heißt auf jeden Fall?", found("auf jeden Fall", None, "definitely", "phrase")),
    # The card has another form than the word they said.
    ("Was heißt stehe auf?", found("aufstehen", None, "to get up", "verb")),
])
def test_what_they_ask_for_gets_its_card_whatever_it_is(asked, given):
    """„Was bedeutet ohne Milch?“ got none (2026-12-26)."""
    model = FakeTextModel().reply(given)
    before = "N: Ohne Zucker? Auf jeden Fall! Ich stehe um sieben auf. Guten Rutsch!"
    [card] = talk(before, f"M: {asked}", "N: Gern.", model=model)
    assert (card["lemma"], card["gloss"], card["source"]) == (given.lemma, given.gloss, "asked")
    assert "a fixed expression" in model.calls[0]["instructions"]
    asked_for = {"auf jeden Fall": "auf jeden", "Guten Rutsch": "guten", "aufstehen": "stehe"}
    assert model.calls[0]["input"].startswith(
        f"WORD: {asked_for.get(given.lemma, given.lemma)}\nSAID: ")


def test_a_verbs_ending_is_no_new_word():
    said = "N: „Wohnt“ ist für „er“, ja?"
    assert talk(said, model=FakeTextModel().reply(found("wohnen", None, "to live", "verb"))) == []
    asked = FakeTextModel().reply(found("wohnen", None, "to live", "verb"))
    assert [c["lemma"] for c in talk("M: Was heißt wohnt?", model=asked)] == ["wohnen"]


def test_a_model_that_fails_or_is_slow_leaves_the_card_to_the_analyzer():
    for model in (FakeTextModel(), FakeTextModel().reply(found("Katze", "die"), delay=1.0)):
        spotter = WordSpotter(WORDS, settled=0.01, lookup=0.01)
        assert talk("N: Sag „die Katze“, bitte.", "M: Was heißt Brot?", "N: Gut.",
                    model=model, spotter=spotter)[0]["lemma"] == "Brot"


def test_only_so_many_are_looked_up():
    model = FakeTextModel()
    talk(*(f"N: Sag „die {a}{b}latte“, bitte." for a in "BKLMP" for b in "aeo"), model=model)
    assert len(model.calls) == MOST_LOOKUPS


# ---- Where it is --------------------------------------------------------------------------------

def moment(call: CallSpec = CallSpec(), **brought) -> Moment:
    call = CallSpec(call.mode, call.topic, call.can, brought, call.play)
    return Moment(MIA, History(), LearnerMemory(), call, NICO, datetime.now(UTC))


def test_it_is_there_in_a_role_play_but_not_in_an_exam():
    e = TableExtra()
    assert len(e.part(moment(table=WORDS)).words) == len(WORDS)
    assert e.part(moment(CallSpec("mission"), table=WORDS)) is not None
    assert e.part(moment(CallSpec("exam", play=Play("exam", "Ask.", "Hallo.")))) is None
    assert e.part(moment()).words == {}  # the topics didn't come: words are looked up


def test_it_reads_the_topics_the_app_has():
    class Topics:
        async def content(self):
            return list(topics())

    cache = ContentCache()
    extra = TableExtra(content=lambda: cache, topics=Topics)
    assert asyncio.run(extra.load(MIA, None)) == WORDS
