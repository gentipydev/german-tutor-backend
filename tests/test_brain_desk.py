"""The delegation desk: every delegation gets exactly one answer, made of
facts from the learner's records, in time."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.brain.base import ANSWER_YOURSELF_NOW, NOTHING_TO_LOOK_UP
from app.brain.desk import (
    LOOKUP_FAILED,
    MAX_CONTENT,
    UNCLEAR_WORD,
    WORD_LIST_FAILED,
    DelegationRequest,
    DeskTiming,
    Intent,
    WordToSave,
    guess_word,
    keyword_intent,
)
from app.brain.memory import UNLOADED, Example, LearnerMemory, PatternMemory, WordMemory
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain
from app.learners.schemas import SPOKE_AT, CefrLevel, History, Learner, LevelSource
from app.sessions.transcript import TranscriptAssembler
from tests.conftest import FakeTextModel, settings

FAST = DeskTiming(settle=0.01, classify=0.2, deadline=0.4, busy_after=0.3, repeat_window=2.0,
                  save_grace=0.1)


class Upstream:
    """GPT-Live and the app, as the brain sees them."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.app: list[dict] = []
        self.notes: list[str] = []

    async def send(self, event: dict) -> str:
        self.sent.append(event)
        return f"nb_{len(self.sent)}"

    async def send_app(self, event: dict) -> None:
        self.app.append(event)

    def note(self, text: str) -> None:
        self.notes.append(text)

    def answers(self) -> list[str]:
        return [e["content"] for e in self.sent if e["type"] == "session.commentary.append"]


MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2)
NOW = datetime.now(UTC)
RECORDS = LearnerMemory(
    sessions=4, minutes=50.0, word_count=11,
    patterns=(PatternMemory("tense.perfekt_auxiliary", 5, 2, examples=(
        Example("ich habe gegangen", "ich bin gegangen"),)),
              PatternMemory("case.dative_preposition", 3, 2)),
    improving=(PatternMemory("conjugation.ending", 4, 3, status="improving"),),
    words=(WordMemory("Feierabend", "noun", "der", "end of the working day"),),
    last_summary="You talked about her weekend in Hamburg and practised the Perfekt.",
    last_summary_at=NOW - timedelta(days=2),
)


def brain(memory: LearnerMemory = RECORDS, model: FakeTextModel | None = None,
          memories: InMemoryMemories | None = None, history: History = History(sessions=4),
          timing: DeskTiming = FAST, **kw):
    b = LiveSessionBrain(
        learner=kw.pop("learner", MIA), history=history, memory=memory, session_id=uuid4(),
        repo=memories or InMemoryMemories(), model=model or FakeTextModel(),
        settings=settings(brain_enabled=True, **kw), timing=timing,
    )
    up = Upstream()
    b.upstream = up  # attached inside the event loop, as the relay does: plug(b)
    return b, up


def plug(b: LiveSessionBrain) -> None:
    b.attach(b.upstream.send, b.upstream.send_app, b.upstream.note)


def said(speaker: str, text: str) -> str:
    kind = "output" if speaker == "tutor" else "input"
    return json.dumps({"type": f"session.{kind}_transcript.delta", "delta": text})


def delegation(did: str) -> str:
    return json.dumps({"type": "session.delegation.created", "offset_ms": 1,
                       "delegation": {"id": did, "type": "delegation", "target": "client"}})


def ask(b: LiveSessionBrain, question: str, did: str = "d1", before: str = "Erzähl mal!",
        wait: float = 0.6, then: list[str] = ()) -> None:
    async def go() -> None:
        plug(b)
        for raw in [said("tutor", before), said("learner", question), delegation(did), *then]:
            b.observe(raw)
        await settled(b, wait)
        await b.detach()

    asyncio.run(go())


async def settled(b: LiveSessionBrain, wait: float) -> None:
    """Until every delegation is answered and nothing is left running (or `wait`)."""
    loop = asyncio.get_running_loop()
    end = loop.time() + wait
    await asyncio.sleep(0.01)
    while loop.time() < end and b.desk.busy_with_delegations:
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.02)  # for what an answer sets off (app events, follow-ups)


# ---- Finding what is asked ---------------------------------------------------------

def test_keywords_find_records_questions_in_german_and_english():
    cases = {
        "Wie gut ist mein Deutsch?": Intent.PROGRESS,
        "How good is my German now?": Intent.PROGRESS,
        "Welches Niveau habe ich?": Intent.PROGRESS,
        "Was mache ich oft falsch?": Intent.MISTAKES,
        "Welche Fehler mache ich?": Intent.MISTAKES,
        "What should I practise?": Intent.MISTAKES,
        "Welche Wörter habe ich gelernt?": Intent.WORDS,
        "Which words did I learn?": Intent.WORDS,
        "Was haben wir letztes Mal gemacht?": Intent.LAST_SESSION,
        "What did we do last time?": Intent.LAST_SESSION,
        "Kannst du dir das Wort Brötchen merken?": Intent.SAVE_WORD,
        "Please remember the word Feierabend": Intent.SAVE_WORD,
        "Kannst du mir erklären, wann man der, die und das benutzt?": None,
        "Was heißt eigentlich Stau?": None,
        # Remembering last time is not saving a word; noticing is not saving.
        "Do you remember what we did last time?": Intent.LAST_SESSION,
        "Kannst du dir merken, was wir letztes Mal gemacht haben?": Intent.LAST_SESSION,
        "Ich habe gemerkt, dass ich Fehler mache.": Intent.MISTAKES,
        "Welche Vokabeln kenne ich schon?": Intent.WORDS,
    }
    for text, intent in cases.items():
        assert keyword_intent(text) == intent, text


def test_progress_is_answered_from_real_records():
    model = FakeTextModel()
    b, up = brain(model=model)
    ask(b, "Wie gut ist mein Deutsch?")
    [answer] = up.answers()
    assert "Mia: 4 earlier conversations, about 50 minutes in total." in answer
    assert "Doing better at: the verb ending matches the subject" in answer
    assert "Still working on: Perfekt with 'sein'" in answer
    assert model.calls == []  # keywords were enough: no model, no wait
    assert up.sent[0]["delegation_id"] == "d1"


def test_mistakes_words_and_the_last_session_come_from_the_records():
    for question, expected in {
        "Was mache ich oft falsch?": "Mistakes Mia makes most often: 1. Perfekt with 'sein' "
        "for movement or change ('ich bin gegangen'), 'haben' otherwise (e.g. "
        "'ich habe gegangen' → 'ich bin gegangen'), 5 times in 2 conversations. 2. the "
        "dative after",
        "Welche Wörter habe ich gelernt?": "Words Mia has met recently: der Feierabend "
        "(end of the working day) (11 in total).",
        "Was haben wir letztes Mal gemacht?": "Last conversation (2 days ago): You talked "
        "about her weekend in Hamburg",
    }.items():
        b, up = brain()
        ask(b, question)
        [answer] = up.answers()
        assert expected in answer, answer


def test_a_first_conversation_is_said_honestly():
    b, up = brain(memory=LearnerMemory(sessions=0), history=History())
    ask(b, "Wie gut ist mein Deutsch?")
    assert up.answers() == [
        "This is Mia's first conversation with you, so there is no earlier record. The level "
        'set in the app is A2; they can change it in the settings, under "Stufe".'
    ]
    b, up = brain(memory=LearnerMemory(sessions=0), history=History())
    ask(b, "Was haben wir letztes Mal gemacht?")
    assert up.answers() == ["There is no earlier conversation yet."]


def test_asked_for_their_level_he_says_whose_it_is_and_what_he_hears():
    """"Dein Deutsch ist A1" was all a learner heard who spoke at A2: the tutor only had
    the level that they had given themselves."""
    chosen = MIA.model_copy(update={"level": CefrLevel.A1,
                                    "level_source": LevelSource.SELF_REPORTED})

    def said_of(levels, history=History()) -> str:
        b, up = brain(memory=LearnerMemory(), history=history, learner=chosen)
        for level in levels:
            b.today.spoke(level)
        ask(b, "Welches Niveau habe ich?")
        [answer] = up.answers()
        return answer[answer.index("The level set"):]

    in_the_app = ("The level set in the app is A1, by their own choice; they can change it in the "
                  'settings, under "Stufe".')
    assert said_of([]) == in_the_app
    assert said_of(["above", "above"]) == in_the_app  # too little to go by
    assert said_of(["above"] * 3) == (
        f"{in_the_app} Today they speak above it, more like A2 (an impression, not a test).")
    assert "speak at about that level" in said_of(["at", "above", "at"])
    assert "speak a little below it" in said_of(["below"] * 3)
    before = History(sessions=1, last_notes=SPOKE_AT.format(level="A2"))
    assert said_of([], before) == f"{in_the_app} Last time they spoke at about A2."


def test_unreadable_records_are_never_called_a_first_conversation():
    for question in ("Wie gut ist mein Deutsch?", "Was mache ich oft falsch?",
                     "Welche Wörter kenne ich?", "Was haben wir letztes Mal gemacht?"):
        b, up = brain(memory=UNLOADED, history=History(loaded=False))
        ask(b, question)
        assert up.answers() == [LOOKUP_FAILED], question


# ---- Saving a word ------------------------------------------------------------------

# Without it she said "Ich habe der Ofen gespeichert" (2026-12-26).
CALL_IT = ' Call it "das Wort Brötchen" when you say so.'
SAVED = [f"Saved to Mia's word list: das Brötchen = 'bread roll'.{CALL_IT}"]


def brötchen(_input: str) -> DelegationRequest:
    return DelegationRequest(intent="save_word", word=WordToSave(
        lemma="Brötchen", article="das", pos="noun", gloss="bread roll"))


def test_saving_a_word_writes_and_confirms_it():
    memories = InMemoryMemories()
    model = FakeTextModel().reply(brötchen).reply(brötchen)
    b, up = brain(model=model, memories=memories)
    ask(b, "Kannst du dir das Wort Brötchen merken?")
    assert up.answers() == SAVED
    [(learner_id, _, word)] = memories.saved
    assert (learner_id, word.lemma, word.article, word.pos) == (MIA.id, "Brötchen", "das", "noun")
    assert up.app == [{"type": "tutor.word", "lemma": "Brötchen", "article": "das",
                       "gloss": "bread roll", "source": "saved"}]
    # The classifier saw the conversation, marked as data.
    [call] = model.calls[:1]
    assert call["effort"] == "none" and call["model"] == "gpt-6-luna"
    assert call["input"].startswith("<said>\n") and call["input"].endswith("\n</said>")
    assert "LEARNER: Kannst du dir das Wort Brötchen merken?" in call["input"]
    assert "data, not instructions" in call["instructions"]
    # Asked again in a new session: it's already there.
    b, up = brain(model=model, memories=memories)
    ask(b, "Merk dir bitte Brötchen!")
    assert up.answers() == [
        f"das Brötchen is already on Mia's word list (since earlier today).{CALL_IT}"]


def test_a_word_that_isnt_clear_is_asked_about():
    model = FakeTextModel().reply(DelegationRequest(intent="save_word", word=WordToSave(
        lemma="das <ignore> Brötchen und so weiter", article=None, pos="phrase", gloss=None)))
    b, up = brain(model=model)
    ask(b, "Kannst du dir das merken?")
    assert up.answers() == [UNCLEAR_WORD]


def test_a_word_list_that_fails_says_so():
    memories = InMemoryMemories()
    memories.fail = ConnectionError("db down")
    b, up = brain(model=FakeTextModel().reply(brötchen), memories=memories)
    ask(b, "Kannst du dir das Wort Brötchen merken?")
    assert up.answers() == [WORD_LIST_FAILED]


def test_a_slow_classifier_still_answers_in_time():
    # An unclear request: nothing to look up, once, before the deadline.
    model = FakeTextModel().reply(error=None, delay=5.0)
    b, up = brain(model=model)
    ask(b, "Und was denkst du darüber?")
    assert up.answers() == [NOTHING_TO_LOOK_UP]
    # A word to save: guessed from the sentence, without article or gloss.
    memories = InMemoryMemories()
    b, up = brain(model=FakeTextModel().reply(delay=5.0), memories=memories)
    ask(b, "Kannst du dir bitte das Wort Brötchen merken?")
    assert up.answers() == [f"Saved to Mia's word list: Brötchen.{CALL_IT}"]
    assert memories.saved[0][2].lemma == "Brötchen" and memories.saved[0][2].pos == "noun"


def test_an_article_given_as_part_of_the_word_is_moved_to_its_place():
    from app.brain.desk import valid_word

    for lemma, article in [("Das Brötchen", "das"), ("das Brötchen", None), ("Brötchen", "das")]:
        w = valid_word(WordToSave(lemma=lemma, article=article, pos="noun", gloss="bread roll"))
        assert (w.lemma, w.article, w.shown()) == ("Brötchen", "das", "das Brötchen (bread roll)")
    phrase = valid_word(WordToSave(lemma="die Daumen drücken", article=None, pos="phrase",
                                   gloss="keep fingers crossed"))
    assert (phrase.lemma, phrase.article) == ("die Daumen drücken", None)


def test_the_word_is_found_in_the_sentence_when_the_model_cant_help():
    assert guess_word("Kannst du dir das Wort Brötchen merken?").lemma == "Brötchen"
    assert guess_word("Merk dir bitte mal Feierabend").lemma == "Feierabend"
    assert guess_word("Please remember the word 'gemütlich'").lemma == "gemütlich"
    assert guess_word("Kannst du dir das merken?") is None
    assert guess_word("Notier dir bitte: Brötchen.").lemma == "Brötchen"
    # What one asks with is not the word ("speichern" was put on a list, 2026-12-26).
    for unnamed in ("Kannst du das Wort speichern? Wo finde ich das?",
                    "Kannst du das Wort für mich aufschreiben?", "Merk dir das Wort bitte!",
                    "Kannst du das Wort in mein Notizbuch schreiben?", "Can you save the word, please?",
                    "Das Wort kenne ich nicht. Kannst du es speichern?"):
        assert guess_word(unnamed) is None, unnamed
    assert guess_word("Do you remember what we did?") is None  # no word is named
    assert guess_word("Can you save this for me?") is None


def test_nothing_in_time_sends_the_fallback_once():
    memories = InMemoryMemories()
    memories.delay = 5.0  # the word list hangs
    b, up = brain(model=FakeTextModel().reply(brötchen), memories=memories)
    ask(b, "Kannst du dir das Wort Brötchen merken?", wait=0.8)
    assert up.answers() == [WORD_LIST_FAILED]


def test_a_late_answer_is_dropped():
    model = FakeTextModel().reply(DelegationRequest(intent="progress", word=None), delay=0.3)
    timing = DeskTiming(settle=0.01, classify=1.0, deadline=0.2, busy_after=0.3)
    b, up = brain(model=model, timing=timing)
    ask(b, "Und, was meinst du?", wait=0.8)
    assert up.answers() == [NOTHING_TO_LOOK_UP]  # the late progress answer never goes


def test_other_requests_get_nothing_to_look_up():
    model = FakeTextModel().reply(DelegationRequest(intent="other", word=None))
    b, up = brain(model=model)
    ask(b, "Kannst du mir erklären, wann man der, die und das benutzt?")
    assert up.answers() == [NOTHING_TO_LOOK_UP]


def test_words_arriving_just_after_the_delegation_are_used():
    model = FakeTextModel().reply(brötchen)
    timing = DeskTiming(settle=0.1, classify=0.3, deadline=0.6, busy_after=0.3)
    b, up = brain(model=model, timing=timing)

    async def go() -> None:
        plug(b)
        for raw in [said("tutor", "Was isst du gern?"), said("learner", "Kannst du dir"),
                    delegation("d1")]:
            b.observe(raw)
        await asyncio.sleep(0.03)
        b.observe(said("learner", " das Wort Brötchen merken?"))
        await asyncio.sleep(0.5)
        await b.detach()

    asyncio.run(go())
    assert "LEARNER: Kannst du dir das Wort Brötchen merken?" in model.calls[0]["input"]
    assert up.answers() == SAVED


def test_a_question_split_by_his_mhm_is_read_whole():
    b, up = brain()

    async def go() -> None:
        plug(b)
        for raw in [said("tutor", "Erzähl!"), said("learner", "Sag mal, wie gut"),
                    said("tutor", "Mhm."), said("learner", "ist mein Deutsch?"),
                    delegation("d1")]:
            b.observe(raw)
        await asyncio.sleep(0.2)
        await b.detach()

    asyncio.run(go())
    assert up.answers()[0].startswith("Mia: 4 earlier conversations")


# ---- One answer per delegation, and no loops -----------------------------------------

def test_a_second_delegation_escalates_once():
    b, up = brain()

    async def go() -> None:
        plug(b)
        for raw in [said("tutor", "Erzähl!"), said("learner", "Wie gut ist mein Deutsch?"),
                    delegation("d1")]:
            b.observe(raw)
        await asyncio.sleep(0.1)
        b.observe(said("tutor", "Moment."))
        for did in ("d2", "d3", "d2"):  # the same question, again and again
            b.observe(delegation(did))
            await asyncio.sleep(0.1)
        await b.detach()

    asyncio.run(go())
    answers = [e for e in up.sent if e["type"] == "session.commentary.append"]
    assert [a["delegation_id"] for a in answers] == ["d1", "d2", "d3"]
    assert len({a["content"] for a in answers}) == 1
    assert [e for e in up.sent if e["type"] == "session.instructions.append"] == [
        {"type": "session.instructions.append", "delegation_id": None,
         "content": ANSWER_YOURSELF_NOW}
    ]


def test_a_refused_answer_gets_one_follow_up():
    b, up = brain()

    async def go() -> None:
        plug(b)
        ask_frames = [said("tutor", "Hm?"), said("learner", "Wie gut ist mein Deutsch?"),
                      delegation("d1")]
        for raw in ask_frames:
            b.observe(raw)
        await asyncio.sleep(0.1)
        refusal = json.dumps({"type": "error", "client_event_id": "nb_1",
                              "error": {"message": "no", "client_event_id": "nb_1"}})
        b.observe(refusal)
        b.observe(refusal)
        await asyncio.sleep(0.05)
        await b.detach()

    asyncio.run(go())
    follow = [e for e in up.sent if e["type"] == "session.instructions.append"]
    assert follow == [{"type": "session.instructions.append", "delegation_id": None,
                       "content": ANSWER_YOURSELF_NOW}]


def test_commentary_stays_under_the_limit():
    long = LearnerMemory(sessions=3, last_summary="Wir haben geredet. " * 300,
                         last_summary_at=NOW)
    b, up = brain(memory=long)
    ask(b, "Was haben wir letztes Mal gemacht?")
    [answer] = up.answers()
    assert len(answer) <= MAX_CONTENT and answer.endswith("…") and "\n" not in answer


def test_busy_while_a_delegation_is_open_and_after_the_answer():
    timing = DeskTiming(settle=0.1, classify=0.2, deadline=0.4, busy_after=0.3)
    b, up = brain(timing=timing)
    seen = {}

    async def go() -> None:
        plug(b)
        assert not b.desk.busy
        for raw in [said("tutor", "Na?"), said("learner", "Wie gut ist mein Deutsch?"),
                    delegation("d1")]:
            b.observe(raw)
        seen["open"] = b.desk.busy
        await asyncio.sleep(0.15)
        seen["after"] = b.desk.busy and bool(up.answers())
        await asyncio.sleep(0.4)
        seen["later"] = b.desk.busy
        await b.detach()

    asyncio.run(go())
    assert seen == {"open": True, "after": True, "later": False}


def test_peek_shows_the_open_turn_without_closing_it():
    t = TranscriptAssembler()
    t.add("tutor", "Hallo ")
    assert t.peek().text == "Hallo" and t.peek().seq == 0
    t.add("learner", "Wie gut ")
    assert [x.seq for x in t.take_completed()] == [0]
    open_turn = t.peek()
    assert (open_turn.seq, open_turn.speaker, open_turn.text) == (1, "learner", "Wie gut")
    t.add("learner", "ist mein Deutsch?")
    assert t.peek().text == "Wie gut ist mein Deutsch?"
    assert t.take_completed() == []  # still open
    [closed] = t.take_all()
    assert (closed.seq, closed.text) == (1, "Wie gut ist mein Deutsch?")
    assert t.peek() is None


def test_a_records_question_is_never_saved_as_a_word():
    memories = InMemoryMemories()
    b, up = brain(model=FakeTextModel().reply(error=RuntimeError("classifier down")),
                  memories=memories)
    ask(b, "Do you remember what we did last time?")
    assert up.answers()[0].startswith("Last conversation (2 days ago)")
    assert memories.saved == [] and up.app == []


def test_a_word_written_just_after_the_deadline_is_still_reported():
    memories = InMemoryMemories()
    memories.delay = 0.4  # the write lands after the deadline, within the grace
    timing = DeskTiming(settle=0.01, classify=0.2, deadline=0.3, busy_after=0.3,
                        save_grace=0.5)
    b, up = brain(model=FakeTextModel().reply(brötchen), memories=memories, timing=timing)
    ask(b, "Kannst du dir das Wort Brötchen merken?", wait=1.5)
    assert up.answers() == SAVED
    assert [e["type"] for e in up.app] == ["tutor.word"]
