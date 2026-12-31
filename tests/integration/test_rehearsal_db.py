"""What a rehearsal was about, on a real database and through the app's own routes: it is in
the learner's notebook and nowhere else. An appointment at the doctor's because of the
"Blinddarm": the word is in the reason, in the three sentences, in the talk, in a mistake, in
a new word and in the sentence said again. Once the rehearsal comes to its end; once the
server stops in the middle of it, and what is left is reviewed later (tried on 30 December:
title and summary said "Mia hat Rückenschmerzen", and the tutor could quote it)."""

import asyncio
import json
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import WebSocketDisconnect

from app.api.routes import live as live_route
from app.api.routes.appointments import get_appointments_model
from app.api.routes.chat import get_chat_model
from app.appointments.extra import AppointmentsExtra
from app.appointments.personal import DraftPhrase, Fitted, Tries, Wordings, get_tries, get_wordings
from app.appointments.repository import SqlAppointments, get_appointments
from app.brain.analyzer import Finding
from app.brain.clean_copy import CleanCopy
from app.brain.repository import SqlMemoryRepository, get_memory_repo
from app.brain.review import SentenceToSay, SessionReview, review_session
from app.chat.answers import Answers, get_answers
from app.chat.repository import SqlChats, get_chats
from app.core.config import get_settings
from app.facts.extra import FactsExtra
from app.facts.repository import SqlFacts, get_facts
from app.learners.repository import SqlLearnerRepository, get_learner_repo
from app.live.extras import get_extras
from app.main import app
from app.notebook.repository import SqlNotebookRepository, get_notebook_repo
from app.say_again.repository import SqlSentences
from app.sessions.allowance import SqlCallLog, get_call_log
from app.sessions.recorder import CallMeta, SessionRecorder, get_recorder_factory
from tests.chat.conftest import FakeWriter
from tests.conftest import FakeTextModel, bearer, make_token, settings

WORD = "blinddarm"
FITTED = Fitted(reason="schmerzen", situation_de="Du bist beim Arzt, weil dein Blinddarm wehtut.",
                situation_en="You're at the doctor's because your appendix hurts.", phrases=[
                    DraftPhrase(de="Ich habe Schmerzen am Blinddarm.",
                                en="My appendix hurts."),
                    DraftPhrase(de="Muss mein Blinddarm raus?",
                                en="Does my appendix have to come out?"),
                    DraftPhrase(de="Kann ich mit dem Blinddarm arbeiten?",
                                en="Can I work with this appendix?")])
TALK = [("tutor", "Guten Tag! Was fehlt Ihnen?"),
        ("learner", "Ich habe seit Montag Schmerz am Blinddarm."),
        ("tutor", "Schmerzen am Blinddarm, ich verstehe. Seit wann?"),
        ("learner", "Seit Montag. Muss mein Blinddarm raus?"),
        ("tutor", "Das sehen wir gleich. Kommen Sie bitte mit."),
        ("learner", "Danke, auf Wiedersehen!")]
# Where the learner's own notebook keeps it: the talk and its clean copy, its corrections,
# the words, the sentence to say again. The page says so.
NOTEBOOK = {"session_turns.text", "tutor_sessions.clean_lines", "session_findings.payload",
            "learner_mistakes.examples", "learner_words.lemma", "learner_words.lemma_key",
            "session_sentences.said", "session_sentences.sentence"}


@pytest.fixture
def mia(raw_db, local_sessions) -> UUID:
    if raw_db.val("select to_regclass('public.appointments')") is None:
        pytest.skip("the local database has no appointments yet: supabase db reset")
    who = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", who)
    raw_db.exec("insert into public.learners (id, display_name, level) values ($1, 'Mia', 'A2')",
                who)
    yield who
    raw_db.exec("delete from auth.users where id = $1", who)


def _gives(made):
    return lambda: made


class World:
    """The server with its real repositories, and GPT-Live and the models as stand-ins."""

    def __init__(self, client, db, sessions, monkeypatch, who: UUID) -> None:
        self.client, self.db, self.who = client, db, who
        self.me = bearer(make_token(who))
        self.memories = SqlMemoryRepository(sessions)
        self.facts, self.sentences = SqlFacts(sessions), SqlSentences(sessions)
        self.words, self.learns, self.writer = FakeTextModel(), FakeTextModel(), FakeWriter()
        self.settings = settings(features="appointments,facts,chat", brain_enabled=True)
        theirs, held, tries, answers = SqlAppointments(sessions), Wordings(), Tries(), Answers()
        self.extras = (AppointmentsExtra(lambda: theirs, lambda: self.facts, lambda: held),
                       FactsExtra(lambda: self.facts, lambda _: self.learns,
                                  lambda: self.settings))
        for get, made in {
            get_settings: self.settings, get_appointments: theirs, get_wordings: held,
            get_tries: tries, get_appointments_model: self.words, get_facts: self.facts,
            get_memory_repo: self.memories, get_learner_repo: SqlLearnerRepository(sessions),
            get_call_log: SqlCallLog(sessions, 900), get_extras: self.extras,
            get_chats: SqlChats(sessions), get_chat_model: self.writer, get_answers: answers,
            get_notebook_repo: SqlNotebookRepository(sessions),
            get_recorder_factory: lambda learner, start, call=CallMeta(): SessionRecorder(
                sessions, call.session_id, flush_every=0.05, opening=call.opening),
        }.items():
            app.dependency_overrides[get] = _gives(made)
        self.talk: list[tuple[str, str]] = []
        self.start: dict = {}
        monkeypatch.setattr(live_route, "relay", self._relay)

    async def _relay(self, websocket, settings, start, on_event, brain=None, guard=None,
                     replaced=None) -> str:
        self.start = start["session"]
        kinds = {"learner": "input", "tutor": "output"}
        for who, text in self.talk:
            raw = json.dumps({"type": f"session.{kinds[who]}_transcript.delta", "delta": text})
            on_event(raw)
            if guard is not None:
                guard.observe(raw)
        await asyncio.sleep(0.3)  # (every turn but the last is written by then)
        await websocket.send_text('{"type": "session.started"}')
        return "client"

    def call(self, query: str = "", talk=()) -> str:
        """Everything he is told as it starts."""
        self.talk = list(talk)
        with self.client.websocket_connect(f"/v1/live{query}", headers=self.me) as phone:
            with suppress(WebSocketDisconnect):  # once all of it is written
                while phone.receive_json()["type"] != "call.refused":
                    pass
        return json.dumps(self.start, ensure_ascii=False)

    def write(self, text: str) -> str:
        """The same where the two write, with his first line."""
        page = self.client.get("/v1/me/chat", headers=self.me).json()
        self.client.post("/v1/me/chat/messages", json={
            "text": text, "opening": (page["opening"] or {}).get("key")}, headers={
            **self.me, "Idempotency-Key": f"key-{uuid4()}"})
        return json.dumps([page["opening"], self.writer.written[-1]], ensure_ascii=False,
                          default=str)

    def review(self, sid: UUID) -> None:
        """What the brain finds in the talk, and a review that names it everywhere."""
        async def work() -> str:
            await self.memories.add_findings(sid, self.who, [
                Finding(1, 0, "exchange", None, {"seqs": [1, 3, 5]}, None, "m"),
                Finding(1, 0, "mistake", "plural.noun", {
                    "said": "Schmerz am Blinddarm", "correct": "Schmerzen am Blinddarm"}, 0.95,
                    "m"),
                Finding(1, 0, "word", None, {
                    "lemma": "Blinddarm", "pos": "noun", "article": "der", "gloss": "appendix",
                    "source": "taught"}, None, "m")])
            found = (await self.memories.load_session(sid)).findings
            slip = next(f.id for f in found if f.kind == "mistake")
            ill = "Mia hat Schmerzen am Blinddarm."
            model = FakeTextModel().reply(SessionReview(
                summary=ill, notes_for_next_time=ill, title_de="Mein Blinddarm",
                title_en="My Blinddarm", recap_de=ill, recap_en=ill, rejected_findings=[],
                wrong_words=[], confirmed_findings=[], level="A2", say_again=[SentenceToSay(
                    finding=slip, sentence="Ich habe Schmerzen am Blinddarm.")])).copy(
                        CleanCopy(changes=[]))
            return await review_session(sid, repo=self.memories, model=model,
                                        settings=self.settings, extras=self.extras)

        assert asyncio.run(work()) == "done"
        assert asyncio.run(self.sentences.practised(self.who, sid, 0))

    def holding(self) -> set[str]:
        """The columns that have the word somewhere, whoever's it is."""
        columns = self.db.rows(
            "select table_name as t, column_name as c from information_schema.columns "
            "where table_schema = 'public' and data_type in ('text', 'jsonb', 'json', "
            "'character varying', 'ARRAY')")
        return {f'{x["t"]}.{x["c"]}' for x in columns if self.db.val(
            f'select exists (select 1 from public."{x["t"]}" where "{x["c"]}"::text ilike $1)',
            f"%{WORD}%")}


@pytest.fixture
def world(client, raw_db, local_sessions, monkeypatch, mia) -> World:
    return World(client, raw_db, local_sessions, monkeypatch, mia)


@pytest.mark.parametrize("stops", [False, True], ids=["to its end", "the server stops"])
def test_what_it_was_about_is_in_the_notebook_alone(world, raw_db, monkeypatch, stops):
    world.words.reply(FITTED)
    i, me = uuid4(), world.me
    a = world.client.put(f"/v1/appointments/{i}", headers=me, json={
        "situation": "arzt", "at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        "matter": "Mein Blinddarm tut weh."}).json()
    assert all(WORD in p["de"].lower() for p in a["phrases"]) and a["kept"] is False
    if stops:  # nothing of what comes after a call is ever done
        async def gone(*_args, **_kwargs) -> None: ...
        monkeypatch.setattr(live_route, "_close_off", gone)
    told = world.call(f"?play=appointments&item={i}&round=2&can=scene,no_play", TALK)
    assert told.lower().count(WORD) >= 4  # in the rehearsal itself he knows it, of course
    monkeypatch.undo()
    monkeypatch.setattr(live_route, "relay", world._relay)

    row = raw_db.row("select id, ended_at, mission_result::text as result from "
                     "public.tutor_sessions where learner_id = $1", world.who)
    result = json.loads(row["result"])
    assert (result["appointment"], result["round"]) == (str(i), 2)
    shown = world.client.get(f"/v1/me/calls/{row['id']}", headers=me).json()["mission"]
    if stops:
        assert row["ended_at"] is None and result == {
            "appointment": str(i), "round": 2, "begun": True}
        assert shown is None  # the app has nothing to show for that
        raw_db.exec("update public.tutor_sessions set started_at = started_at - interval '1 day' "
                    "where id = $1", row["id"])
        assert row["id"] in asyncio.run(world.memories.stale(1000))
    else:
        assert result["used"] == [0, 1] and shown == result
    world.review(row["id"])

    # It is in the learner's notebook, as the page says ...
    page = world.client.get(f"/v1/notebook/conversations/{row['id']}", headers=me).json()
    assert WORD in json.dumps(page).lower()
    assert world.holding() == NOTEBOOK
    # ... under a title of ours, and in nothing that is written about it.
    kept = raw_db.row("select title_de, title_en, summary, notes_for_next_time, recap_de, recap_en, "
                      "instructions, mission_result::text as result from public.tutor_sessions "
                      "where id = $1", row["id"])
    assert kept["title_de"] == "Dein Termin" and all(kept.values())
    # The tutor: in the next call, with either of the two, and in the next text talk.
    for query in ("", "?tutor=emma"):
        told = world.call(query, [("tutor", "Hallo!"), ("learner", "Hallo!")])
        assert WORD not in told.lower() and "Last time they rehearsed an appointment" in told
    told = world.write("Hallo, wie geht es dir?")
    assert "rehearsed" in told and WORD not in told.lower()
    # Nor was it learnt as something of their life.
    assert world.learns.calls == []


def test_the_same_word_in_a_usual_talk_is_remembered(world, raw_db):
    """Or the test above would prove nothing."""
    world.call("", TALK)
    sid = raw_db.val("select id from public.tutor_sessions where learner_id = $1", world.who)
    world.review(sid)
    assert world.call().lower().count(WORD) >= 3
    assert WORD in world.write("Hallo!").lower()
