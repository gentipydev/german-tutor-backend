"""Two tutors, one backend: Emma speaks as herself wherever Nico is named, and
Nico, the default, is exactly who he was."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.brain.analyzer import ANALYZE_PROMPT, ExchangeAnalysis, analyze_prompt
from app.brain.desk import CLASSIFY_PROMPT, Intent, classify_prompt, facts_for, said_block
from app.brain.memory import LearnerMemory, Today
from app.brain.repository import InMemoryMemories
from app.brain.review import REVIEW_PROMPT, SessionReview, review_prompt, review_session
from app.learners import repository as learner_repo
from app.learners.schemas import (
    History,
    Learner,
    LearnerPatch,
    Preferences,
    PreferencesPatch,
)
from app.live.relay import session_start
from app.notebook import repository as notebook_repo
from app.sessions.transcript import Turn
from app.tutor.persona import greeting_for, instructions_for
from app.tutor.registry import (
    EMMA,
    NICO,
    TUTORS,
    Gender,
    TutorId,
    tutor_named,
    tutor_of_prompt,
)
from tests.conftest import FakeTextModel, MemoryRecorder, bearer, make_token, settings

NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
SNAPSHOT = Path(__file__).parent / "snapshots" / "nico_session_start.json"


def learner(tutor: str | None = None, **kw) -> Learner:
    return Learner(id=uuid4(), display_name="Mia", onboarded_at=NOW, goals=["work"],
                   level="A2", preferences=Preferences(tutor=tutor), **kw)


# ---- Who they are ---------------------------------------------------------------

def test_every_tutor_is_whole():
    assert set(TUTORS) == set(TutorId)
    for t in TUTORS.values():
        assert t.name and t.persona and t.gender in Gender
        assert tutor_named(t.id) is t and tutor_named(t.id.value) is t
    # Each has a voice of their own, so a session is never in the wrong one.
    voices = [t.voice for t in TUTORS.values()]
    assert len(set(voices)) == len(voices)
    assert EMMA.voice == "marin" and EMMA.gender == Gender.FEMININE
    assert tutor_named(None) is None and tutor_named("ben") is None


def test_no_choice_is_nico():
    assert learner().tutor is NICO
    assert learner("nico").tutor is NICO
    assert learner("emma").tutor is EMMA


def test_nico_is_exactly_who_he_was():
    """His whole session.start for one learner, word for word. A deliberate
    change to his prompt is a change to this file too."""
    mia = Learner(id="00000000-0000-0000-0000-000000000007", display_name="Mia", level="A2",
                  level_source="self_reported", goals=["work"], onboarded_at=NOW)
    start = session_start(settings(brain_enabled=True), mia)
    assert start == json.loads(SNAPSHOT.read_text())
    assert start["session"]["audio"]["output"]["voice"] == "cedar"


# ---- The choice ------------------------------------------------------------------

def test_the_choice_is_saved_and_only_shown_once_made(client):
    h = bearer()
    assert "tutor" not in client.get("/v1/me", headers=h).json()["preferences"]
    r = client.patch("/v1/me", headers=h, json={"preferences": {"tutor": "emma"}})
    assert r.status_code == 200 and r.json()["preferences"]["tutor"] == "emma"
    assert client.get("/v1/me", headers=h).json()["preferences"]["tutor"] == "emma"
    # Another preference leaves it alone; null goes back to the default.
    r = client.patch("/v1/me", headers=h, json={"preferences": {"address": "sie"}})
    assert r.json()["preferences"]["tutor"] == "emma"
    r = client.patch("/v1/me", headers=h, json={"preferences": {"tutor": None}})
    assert "tutor" not in r.json()["preferences"]


def test_an_unknown_tutor_is_refused_but_never_breaks_a_stored_profile(client):
    r = client.patch("/v1/me", headers=bearer(), json={"preferences": {"tutor": "ben"}})
    assert r.status_code == 422
    with pytest.raises(ValidationError):
        PreferencesPatch(tutor="ben")
    stored = Learner(id=uuid4(), preferences={"tutor": "ben", "address": "sie"})
    assert stored.tutor is NICO and stored.preferences.address == "sie"


def test_the_choice_changes_nothing_else_about_them():
    mia = learner()
    after = LearnerPatch(preferences={"tutor": "emma"}).apply(mia, NOW)
    assert after.tutor is EMMA
    assert after.level == mia.level and after.level_source == mia.level_source
    assert after.goals == mia.goals and after.onboarded_at == mia.onboarded_at


# ---- The live session ------------------------------------------------------------

def test_emma_speaks_as_herself_in_her_own_voice():
    s = session_start(settings(), learner("emma"))["session"]
    assert s["instructions"].startswith(
        "You are Emma, a warm, patient German tutor with a calm, bright voice, talking\n")
    assert "deine Tutorin" in s["instructions"]
    assert "Nico" not in json.dumps(s)
    # Whatever LIVE_VOICES offers, and whatever voice they once chose for Nico.
    assert s["audio"]["output"]["voice"] == "marin"
    picky = learner("emma")
    picky.preferences.voice = "cedar"
    offered = settings(live_voices="cedar")
    assert session_start(offered, picky)["session"]["audio"]["output"]["voice"] == "marin"


def test_they_teach_the_same_way():
    """Only who she is differs: the rest of her prompt is his."""
    for backend in (False, True):
        hers = instructions_for(learner("emma"), History(sessions=2), NOW, backend=backend)
        his = instructions_for(learner("nico"), History(sessions=2), NOW, backend=backend)
        assert hers.split("How to teach:")[1] == his.split("How to teach:")[1]


def test_the_first_greeting_introduces_the_right_one():
    stranger = Learner(id=uuid4(), preferences=Preferences(tutor="emma"))
    assert "Introduce yourself as Emma, their German tutor" in greeting_for(stranger)
    assert "Introduce yourself as Nico, their German tutor" in greeting_for(
        Learner(id=uuid4()))


def test_who_the_app_shows_counts_for_the_conversation(client):
    def started(query: str, saved: str | None) -> dict:
        token = make_token(sub=uuid4())
        if saved:
            client.patch("/v1/me", headers=bearer(token), json={"preferences": {"tutor": saved}})
        MemoryRecorder.instances.clear()
        with client.websocket_connect(f"/v1/live{query}", headers=bearer(token)) as ws:
            ws.receive_json()  # no upstream in tests: an error, then closed
        return MemoryRecorder.instances[0].start_event["session"]

    for query, saved, who, voice in [
        ("", None, "Nico", "cedar"),
        ("", "emma", "Emma", "marin"),
        ("?tutor=emma", None, "Emma", "marin"),
        ("?tutor=nico", "emma", "Nico", "cedar"),  # another device chose since
        ("?tutor=ben", "emma", "Emma", "marin"),  # one we don't have
    ]:
        s = started(query, saved)
        assert s["instructions"].startswith(f"You are {who},"), (query, saved)
        assert s["audio"]["output"]["voice"] == voice, (query, saved)


# ---- After a switch ----------------------------------------------------------------

def test_a_new_tutor_knows_who_they_talked_with():
    h = History(sessions=6, last_started_at=NOW - timedelta(days=1), last_notes="Perfekt next.",
                last_tutor=TutorId.NICO, notes_tutor=TutorId.NICO, by_tutor={TutorId.NICO: 6})
    text = instructions_for(learner("emma"), h, NOW)
    assert ("This is your first conversation with them. They have had 6 conversations with "
            "Nico, another tutor in the app; the last one was yesterday.") in text
    assert "Nico’s notes from last time: Perfekt next." in text
    assert "You have talked" not in text
    greeting = greeting_for(learner("emma"), h)
    assert "introduce yourself as Emma, their new German tutor" in greeting
    assert "learning with Nico until now" in greeting and "Willkommen zurück" not in greeting
    # For Nico nothing has changed.
    assert "You have talked 6 times before; the last time was yesterday." in instructions_for(
        learner(), h, NOW)
    assert "Your notes from last time: Perfekt next." in instructions_for(learner(), h, NOW)


def test_back_with_the_first_one():
    h = History(sessions=7, last_started_at=NOW - timedelta(days=1), last_notes="Dativ.",
                last_tutor=TutorId.EMMA, notes_tutor=TutorId.EMMA,
                by_tutor={TutorId.NICO: 6, TutorId.EMMA: 1})
    text = instructions_for(learner("nico"), h, NOW)
    assert ("You have talked 6 times before; their last conversation, yesterday, was with "
            "Emma, another tutor in the app.") in text
    assert "Emma’s notes from last time: Dativ." in text
    assert "Willkommen zurück" in greeting_for(learner("nico"), h)


def test_the_desk_says_whose_the_last_conversation_was():
    memory = LearnerMemory(sessions=3, last_summary="Mia talked about pizza.",
                           last_summary_at=NOW - timedelta(days=1))
    def said(who, notes_by):
        return facts_for(Intent.LAST_SESSION, who="Mia", memory=memory, today=Today(), now=NOW,
                         history=History(sessions=3, notes_tutor=notes_by), learner=learner(who))
    assert said("emma", TutorId.NICO) == "Last conversation (yesterday, with Nico): Mia talked about pizza."
    assert said("emma", TutorId.EMMA) == "Last conversation (yesterday): Mia talked about pizza."
    assert said(None, None) == "Last conversation (yesterday): Mia talked about pizza."


# ---- The brain -----------------------------------------------------------------------

def test_the_text_models_are_told_the_right_name():
    turns = [Turn(1, "tutor", "Hallo!", 0, 1), Turn(2, "learner", "Hallo.", 1, 2)]
    for his, hers in ((ANALYZE_PROMPT, analyze_prompt(EMMA)),
                      (CLASSIFY_PROMPT, classify_prompt(EMMA)),
                      (REVIEW_PROMPT, review_prompt(EMMA))):
        assert "Nico" in his and "Nico" not in hers
        assert hers.replace("Emma", "Nico") == his
    assert analyze_prompt(NICO) == ANALYZE_PROMPT and review_prompt(NICO) == REVIEW_PROMPT
    assert "EMMA: Hallo!" in said_block(turns, EMMA) and "NICO: Hallo!" in said_block(turns)


def test_a_review_is_written_by_who_was_there():
    turns = [Turn(1, "tutor", "Was hast du gemacht?"), Turn(2, "learner", "Ich habe gestern sehr viel gelesen."),
             Turn(3, "tutor", "Schön, was liest du denn gerade?"),
             Turn(4, "learner", "Das Buch ist von meiner Schwester.")]
    for tutor, other in ((EMMA, "nico"), (NICO, "emma")):
        repo, model, sid = InMemoryMemories(), FakeTextModel(), uuid4()
        # They have chosen the other one since: it's still about who was there.
        repo.add_session(sid, learner(other), turns, tutor=tutor)
        nothing = ExchangeAnalysis(mistakes=[], got_right=[], words=[], level="at", asr_doubt=False)
        model.reply(nothing).reply(nothing).reply(SessionReview(
            summary="s", notes_for_next_time="n", title_de="t", title_en="t", recap_de="d",
            recap_en="e",
            rejected_findings=[], wrong_words=[], confirmed_findings=[], say_again=[], level="A2"))
        done = review_session(sid, repo=repo, model=model, settings=settings(brain_enabled=True))
        assert asyncio.run(done) == "done"
        *analyses, review = model.calls
        assert review["instructions"].startswith(f"You are {tutor.name},")
        assert f"{tutor.label} #1: Was hast du gemacht?" in review["input"]
        assert len(analyses) == 2
        assert all(f"their tutor, {tutor.name}." in a["instructions"] for a in analyses)


# ---- Whose a stored session was ---------------------------------------------------------

def test_a_stored_prompt_says_whose_it_was():
    for t in TUTORS.values():
        assert tutor_of_prompt(instructions_for(learner(t.id.value))) is t
    assert tutor_of_prompt(None) is NICO
    assert tutor_of_prompt("Something older.") is NICO


def test_only_the_tutors_id_leaves_the_database():
    for statement, columns in (
        (notebook_repo.tutors_statement(uuid4(), [uuid4()]), ["id", "tutor"]),
        (learner_repo.sessions_by_tutor_statement(uuid4()), ["tutor", "sessions"]),
        (learner_repo.last_session_statement(uuid4()),
         ["started_at", "tutor", "called_at"]),
        (learner_repo.last_notes_statement(uuid4()), ["notes_for_next_time", "tutor"]),
    ):
        assert [c.name for c in statement.selected_columns] == columns
        text = str(statement.compile(dialect=postgresql.dialect()))
        assert "tutor_sessions.learner_id = %(learner_id_1)s::UUID" in text
        # The prompt is only looked at, once per tutor, to work out the id.
        assert text.count("WHEN (tutor_sessions.instructions LIKE") == len(TUTORS)
        assert text.count("tutor_sessions.instructions") == len(TUTORS)


# ---- The notebook ----------------------------------------------------------------------

def test_the_notebook_names_who_was_there(client, notebook):
    sub = uuid4()
    h = bearer(make_token(sub=sub))
    now = datetime.now(UTC)
    old = notebook.add_session(sub, now - timedelta(days=3), status="done",
                               ended_at=now - timedelta(days=3), recap_de="Hallo.")
    new = notebook.add_session(sub, now - timedelta(days=1), status="done",
                               ended_at=now - timedelta(days=1), recap_de="Hallo.",
                               tutor=TutorId.EMMA)
    notebook.add_word(sub, "Brot", now - timedelta(days=3), first_session_id=old)
    notebook.add_word(sub, "Buch", now - timedelta(days=1), first_session_id=new)
    get = lambda path: client.get(f"/v1/notebook{path}", headers=h).json()  # noqa: E731
    assert get("")["latest"]["tutor"] == "emma"
    words = {w["lemma"]: w for w in get("/words")["items"]}
    assert words["Buch"]["tutor"] == "emma" and "tutor" not in words["Brot"]
    talks = {t["id"]: t for t in get("/conversations")["items"]}
    assert talks[str(new)]["tutor"] == "emma" and "tutor" not in talks[str(old)]
    assert get(f"/conversations/{new}")["tutor"] == "emma"
    assert "tutor" not in get(f"/conversations/{old}")
