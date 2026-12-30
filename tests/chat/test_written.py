"""What the brain and the notebook make of a conversation in writing: its endings are
certain, its review is the small model's, and it is never taken for a call."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.brain.analyzer import ANALYZE_PROMPT, ExchangeAnalysis, MistakeOut, analyze, analyze_prompt
from app.brain.exchanges import Exchange
from app.brain.repository import InMemoryMemories, stale_statement
from app.brain.review import REVIEW_PROMPT, SentenceToSay, SessionReview, review_prompt, review_session
from app.learners.missed_calls import starts_statement
from app.learners.repository import just_agreed_statement, last_session_statement
from app.learners.schemas import CefrLevel, Learner, LearnerPatch
from app.notebook import rules
from app.notebook.repository import SessionRow
from app.sessions.transcript import Turn
from app.tutor.registry import EMMA, NICO
from tests.conftest import FakeTextModel, bearer, make_token, settings

NOW = datetime.now(UTC)
MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2)
WROTE = Exchange(seq=1, seqs=(1,), before="Was machst du?", learner="Ich suche der Schlüssel.",
                 reply="Oh nein!")


def mistake(**kw) -> MistakeOut:
    return MistakeOut(**{"said": "der Schlüssel", "correct": "den Schlüssel",
                         "pattern_key": "case.accusative", "detail": None, "confidence": 0.95,
                         "tutor_corrected": False, "blocks_meaning": False} | kw)


def found(*mistakes: MistakeOut, right=()) -> ExchangeAnalysis:
    return ExchangeAnalysis(mistakes=list(mistakes), got_right=list(right), words=[],
                            level="at", asr_doubt=False)


# ---- The analyzer -----------------------------------------------------------------

def test_a_lone_ending_counts_in_writing_and_not_in_speaking():
    spoken, written = analyze_prompt(NICO), analyze_prompt(NICO, written=True)
    assert spoken == ANALYZE_PROMPT  # a call's is what it was
    assert "speech recognition" in spoken and "Don't flag a single ending" in spoken
    assert "speech recognition" not in written and "recognizer" not in written
    assert "Do flag a wrong ending" in written and "written German chat" in written
    # The rest is the same: the catalog, and what counts as no mistake at all.
    for line in ("Words in English or in the learner's own language", "- case.accusative:"):
        assert line in written
    assert "Nico" not in analyze_prompt(EMMA, written=True)


def test_a_right_use_in_writing_says_nothing_about_speaking():
    model = FakeTextModel().reply(found(mistake(), right=["gender.noun"]))
    a = asyncio.run(analyze(model, settings(), MIA, WROTE, ["gender.noun"],
                            watched=("gender.noun",), written=True))
    assert [(m.key, m.said, m.correct) for m in a.mistakes] == [
        ("case.accusative", "der Schlüssel", "den Schlüssel")]
    assert a.right == []
    assert "KNOWN: none" in model.calls[0]["input"]  # and none is asked for


# ---- The review -------------------------------------------------------------------

TURNS = [Turn(0, "tutor", "Hallo! Was machst du?"), Turn(1, "learner", "Ich suche der Schlüssel."),
         Turn(2, "tutor", "Oh nein! Wo warst du zuletzt?"), Turn(3, "learner", "In die Küche."),
         Turn(4, "tutor", "Schau mal auf den Tisch!")]


def review_of(written: bool) -> tuple[InMemoryMemories, FakeTextModel, dict]:
    repo, sid = InMemoryMemories(), uuid4()
    repo.add_session(sid, MIA, TURNS, ended_at=NOW, written=written)

    def verdict(_input: str) -> SessionReview:
        mine = [f.id for f in repo.findings[sid] if f.kind == "mistake"]
        return SessionReview(
            summary="Mia looked for her key.", notes_for_next_time="Ask about the key.",
            title_de="Der Schlüssel", title_en="The key",
            recap_de="Du hast deinen Schlüssel gesucht.", recap_en="You looked for your key.",
            rejected_findings=[], wrong_words=[], confirmed_findings=[], level="A2",
            say_again=[SentenceToSay(finding=mine[0], sentence="Ich suche den Schlüssel.")])

    model = (FakeTextModel().reply(found(mistake())).reply(found()).reply(verdict))
    assert asyncio.run(review_session(sid, repo=repo, model=model, settings=settings())) == "done"
    return repo, model, repo.reviews[sid]


def test_the_small_model_reviews_what_was_written():
    repo, model, review = review_of(written=True)
    asked = model.calls[-1]
    assert asked["model"] == settings().brain_model != settings().brain_review_model
    assert "speech" not in asked["instructions"] and "in writing" in asked["instructions"]
    assert "Do flag a wrong ending" in model.calls[0]["instructions"]
    assert review["recap_de"] == "Du hast deinen Schlüssel gesucht."
    assert review["title_de"] == "Der Schlüssel"
    # Nothing to write down: it is written.
    assert model.copy_calls == [] and review["clean_lines"] is None
    # The slip counts like one in speaking; there is nothing to say again.
    assert repo.patterns[MIA.id]["case.accusative"].occurrences == 1
    assert review["sentences"] == []


def test_a_calls_review_is_what_it_was():
    _, model, review = review_of(written=False)
    assert model.calls[-1]["model"] == settings().brain_review_model
    assert model.calls[-1]["instructions"] == REVIEW_PROMPT == review_prompt(NICO)
    assert [s.sentence for s in review["sentences"]] == ["Ich suche den Schlüssel."]


def test_every_difference_in_the_reviews_prompt_is_found():
    """A changed sentence in REVIEW_PROMPT must not silently leave writing with the
    words about speech."""
    written = review_prompt(NICO, written=True)
    assert "speech" not in written and "typing slip" in written
    assert "- say_again: always an empty list.\n- level:" in written


def test_an_open_written_conversation_is_not_a_lost_call():
    sql = str(stale_statement(NOW, 20).compile(dialect=postgresql.dialect()))
    assert "tutor_sessions.mode != " in sql


# ---- Not a call -------------------------------------------------------------------

def test_writing_never_takes_the_agreed_calls_place():
    for statement in (last_session_statement(MIA.id), just_agreed_statement(MIA.id),
                      starts_statement(MIA.id, NOW)):
        assert "tutor_sessions.mode != " in str(statement.compile(dialect=postgresql.dialect()))


# ---- The notebook -----------------------------------------------------------------

def test_the_notebook_says_what_was_written(client, learners, notebook):
    mia = uuid4()
    h = bearer(make_token(mia))
    learners.rows[mia] = Learner(id=mia, display_name="Mia", level=CefrLevel.A2)
    call = notebook.add_session(mia, NOW - timedelta(days=1), billed_seconds=600, status="done",
                                ended_at=NOW - timedelta(days=1) + timedelta(minutes=10))
    chat = notebook.add_session(mia, NOW - timedelta(hours=5), billed_seconds=0, status="done",
                                ended_at=NOW - timedelta(hours=4), written=True,
                                recap_de="Du hast mir geschrieben.")
    items = {i["id"]: i for i in client.get("/v1/notebook/conversations", headers=h).json()["items"]}
    assert items[str(chat)]["written"] is True and items[str(chat)]["minutes"] == 0
    assert "written" not in items[str(call)]  # a call's answer has the bytes it had
    overview = client.get("/v1/notebook", headers=h).json()
    assert overview["latest"]["written"] is True and overview["stats"]["minutes"] == 10
    one = client.get(f"/v1/notebook/conversations/{chat}", headers=h).json()
    assert one["written"] is True and one["recap_de"] == "Du hast mir geschrieben."
    assert "written" not in client.get(f"/v1/notebook/conversations/{call}", headers=h).json()


def test_no_review_is_promised_while_they_still_write():
    row = SessionRow(uuid4(), NOW - timedelta(hours=1), status="pending", written=True,
                     last_turn_at=NOW)
    assert rules.status_of(row, NOW) == "none"
    assert rules.reviewing_now([row], NOW) is False
    over = SessionRow(uuid4(), NOW - timedelta(hours=5), ended_at=NOW - timedelta(hours=4),
                      status="pending", written=True)
    assert rules.status_of(over, NOW) == "reviewing"


# ---- The yes to writing -------------------------------------------------------------

def test_writing_has_a_yes_of_its_own():
    before = Learner(id=uuid4())
    assert "writing_consent" not in before.model_dump(mode="json")["preferences"]
    patch = LearnerPatch.model_validate(
        {"preferences": {"writing_consent": {"given": True, "version": 1}}})
    after = patch.apply(before, NOW)
    assert after.preferences.writing_consent.given is True
    assert after.preferences.writing_consent.at == NOW  # the server says when
    assert after.preferences.voice_consent is None
