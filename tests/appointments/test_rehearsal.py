"""The learner's own appointment from the app to the call: made, changed,
deleted, rehearsed with the tutor, and asked about once afterwards."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api.routes.appointments import get_appointments_model
from app.appointments.extra import AppointmentsExtra, Asking, Found
from app.appointments.kept import rehearsed
from app.appointments.models import Appointment
from app.appointments.personal import Tries, Wordings, get_tries, get_wordings
from app.appointments.repository import InMemoryAppointments, get_appointments
from app.appointments.script import first_turn, rehearsal, to_come
from app.appointments.situations import BY_ID, LETTERS, SITUATIONS
from app.brain.repository import InMemoryMemories, StoredFinding
from app.brain.review import SessionReview, review_session
from app.core.config import get_settings
from app.facts.models import new_fact
from app.learners.schemas import Address, CefrLevel, ExplanationAmount, History, Learner, Preferences
from app.live.call import CallSpec
from app.live.extras import Moment, get_extras
from app.main import app
from app.sessions.transcript import Turn
from app.tutor.persona import greeting_for
from app.tutor.registry import EMMA, NICO
from tests.appointments.invented import INVENTED, INVENTED_LETTERS, made_up
from tests.conftest import (
    FakeTextModel,
    MemoryRecorder,
    RecordingBrain,
    bearer,
    make_token,
    settings,
)
from tests.test_calls import _call, fake_relay  # noqa: F401  (a fixture)

MIA = uuid4()
ME = bearer(make_token(MIA))
SOON = timedelta(days=3)
BANK = next(d for w, _, _, d in INVENTED if w == "bank")
DOCTOR = next(d for w, _, _, d in INVENTED if w == "arzt")
PAYS = next((m, d) for w, m, _, d in INVENTED_LETTERS if w == "brief_zahlung")


@pytest.fixture
def repo(client, fake_relay) -> InMemoryAppointments:  # noqa: F811
    repo, held, tries = InMemoryAppointments(), Wordings(), Tries()
    app.dependency_overrides[get_settings] = lambda: settings(
        features="appointments,facts", brain_enabled=True)
    app.dependency_overrides[get_appointments] = lambda: repo
    app.dependency_overrides[get_wordings] = lambda: held
    app.dependency_overrides[get_tries] = lambda: tries
    app.dependency_overrides[get_extras] = lambda: (
        AppointmentsExtra(lambda: repo, lambda: repo.facts, lambda: held),)
    repo.held = held
    return repo


@pytest.fixture
def model(repo) -> FakeTextModel:
    model = FakeTextModel()
    app.dependency_overrides[get_appointments_model] = lambda: model
    return model


def put(client, i=None, where="bank", at=None, matter=None, me=ME, **more):
    at = at or datetime.now(UTC) + SOON
    return client.put(f"/v1/appointments/{i or uuid4()}", headers=me, json={
        "situation": where, "at": at.isoformat(), "matter": matter, **more})


# ---- The routes -------------------------------------------------------------

def test_the_places_come_with_their_facts_and_sources(client, repo):
    got = client.get("/v1/appointments/situations", headers=ME).json()["situations"]
    assert [s["id"] for s in got] == [s.id for s in SITUATIONS]
    bank = next(s for s in got if s["id"] == "bank")
    assert bank["name"] == {"de": "Bank", "en": "Bank"} and len(bank["phrases"]) == 3
    assert all(f["url"].startswith("https://") and f["read"] for f in bank["facts"])


def test_in_their_own_words(client, repo, model):
    model.reply(BANK)
    i = uuid4()
    a = put(client, i, matter="Konto eröffnen, ich bin neu in Deutschland").json()
    assert a["personal"] and a["kept"] and a["id"] == str(i)
    assert a["scene"]["de"].startswith("Du bist neu in Deutschland")
    assert client.get("/v1/appointments", headers=ME).json()["appointments"] == [a]
    # What the tutor knows of it: the date and the kind of place.
    [(who, fact)] = repo.facts.rows.values()
    assert (who, fact.kind, fact.text_de) == (MIA, "appointment", "Termin bei der Bank")


def test_the_reason_for_the_doctor_is_not_kept(client, repo, model):
    model.reply(DOCTOR)
    i = uuid4()
    a = put(client, i, "arzt", matter="Ich habe seit drei Tagen Rückenschmerzen.").json()
    assert a["personal"] and not a["kept"]
    assert a["phrases"][0]["de"] == "Ich habe seit drei Tagen Rückenschmerzen."
    assert repo.rows[i][1].mission is None
    assert [f.text_de for _, f in repo.facts.rows.values()] == ["Termin beim Arzt"]
    repo.held.put(i, None)  # the server started anew
    a = client.get("/v1/appointments", headers=ME).json()["appointments"][0]
    assert not a["personal"] and a["phrases"][0]["de"] == "Seit … geht es mir nicht gut."


def test_the_phone_brings_its_three_sentences_back(client, repo, model):
    model.reply(DOCTOR)
    i, matter = uuid4(), "Ich habe seit drei Tagen Rückenschmerzen."
    a = put(client, i, "arzt", matter=matter).json()
    repo.held.put(i, None)  # the server started anew
    wording = {"scene": a["scene"], "phrases": a["phrases"]}
    again = put(client, i, "arzt", at=datetime.fromisoformat(a["at"]), matter=matter,
                wording=wording).json()
    assert again == a and len(model.calls) == 1  # no model was asked again
    # What a phone sends is checked as a model's words are.
    model.reply(DOCTOR)
    wording["phrases"][0]["de"] = "Ich habe Anspruch auf Antibiotika."
    b = put(client, i, "arzt", matter=matter, wording=wording).json()
    assert "Anspruch" not in str(b) and len(model.calls) == 2


def test_without_a_model_there_is_still_a_rehearsal(client, repo, model):
    model.reply(made_up(phrase="Ich habe Anspruch auf ein Konto.")).reply(error=TimeoutError())
    a = put(client, matter="Konto eröffnen").json()
    assert not a["personal"] and a["phrases"][0]["de"] == "Ich möchte ein Konto eröffnen."
    app.dependency_overrides[get_appointments_model] = lambda: None
    assert put(client, matter="Konto eröffnen").status_code == 200


def test_sent_twice_or_moved_it_is_one_appointment(client, repo, model):
    model.reply(BANK)
    i, at = uuid4(), datetime.now(UTC) + SOON
    first = put(client, i, at=at, matter="Konto eröffnen").json()
    assert put(client, i, at=at).json() == first  # the wording stays
    moved = put(client, i, at=at + timedelta(days=1), day_only=True).json()
    assert moved["personal"] and moved["day_only"] and moved["at"] != first["at"]
    assert len(repo.rows) == len(repo.facts.rows) == 1
    other = put(client, i, "kita", at=at).json()  # another place: its own wording
    assert not other["personal"]


def test_one_is_to_come_and_one_that_is_over_stays(client, repo):
    now = datetime.now(UTC)
    over = put(client, at=now - timedelta(days=1)).json()
    put(client, at=now + timedelta(days=1))
    last = put(client, "11111111-2222-4333-8444-555555555555", "kita",
               at=now + timedelta(days=5)).json()
    got = client.get("/v1/appointments", headers=ME).json()["appointments"]
    assert [a["id"] for a in got] == [over["id"], last["id"]]


def test_deleted_from_either_side_all_of_it_goes(client, repo):
    from app.facts.repository import get_facts
    app.dependency_overrides[get_facts] = lambda: repo.facts
    a = put(client).json()
    assert client.delete(f"/v1/appointments/{a['id']}", headers=ME).status_code == 204
    assert client.get("/v1/me/facts", headers=ME).json() == {"facts": []}
    put(client)
    [fact] = client.get("/v1/me/facts", headers=ME).json()["facts"]
    assert client.delete(f"/v1/me/facts/{fact['id']}", headers=ME).status_code == 204
    assert client.get("/v1/appointments", headers=ME).json() == {"appointments": [], "letters": []}


def test_another_learners_is_as_unknown_as_none(client, repo):
    a = put(client).json()
    ben = bearer(make_token(uuid4()))
    assert client.get("/v1/appointments", headers=ben).json() == {"appointments": [],
                                                                 "letters": []}
    assert client.delete(f"/v1/appointments/{a['id']}", headers=ben).status_code == 404
    assert put(client, a["id"], me=ben).status_code == 404
    assert len(repo.rows) == 1


@pytest.mark.parametrize("body", [
    {"situation": "zoo"}, {"at": "2026-12-30T09:00:00"}, {"at": "2020-01-01T09:00:00Z"},
    {"at": "2099-01-01T09:00:00Z"}, {"matter": "x" * 1001},
])
def test_what_can_not_be_an_appointment(client, repo, body):
    good = {"situation": "bank", "at": (datetime.now(UTC) + SOON).isoformat()}
    r = client.put(f"/v1/appointments/{uuid4()}", headers=ME, json=good | body)
    assert r.status_code == 422 and repo.rows == {}


def test_while_it_is_switched_off_nothing_of_it_is_there(client, repo, fake_relay):  # noqa: F811
    a = put(client).json()
    app.dependency_overrides[get_settings] = lambda: settings(features="")
    assert put(client).status_code == 404
    for path in ("/v1/appointments", "/v1/appointments/situations"):
        assert client.get(path, headers=ME).status_code == 404
    _call(client, f"?play=appointments&item={a['id']}", MIA)
    assert "rehearsal" not in json.dumps(fake_relay["start"])


# ---- The rehearsal ----------------------------------------------------------

def test_the_call_is_their_appointment(client, repo, model, fake_relay):  # noqa: F811
    model.reply(BANK)
    a = put(client, matter="Konto eröffnen, ich bin neu in Deutschland").json()
    fake_relay["feed"] = lambda guard: setattr(
        guard, "learner_turns", lambda: ["Ich möchte ein Konto eröffnen."])
    sent = _call(client, f"?play=appointments&item={a['id']}&can=call", MIA)
    limits = next(e for e in sent if e["type"] == "call.limits")
    assert (limits["mode"], limits["topic"]) == ("mission", None)
    text = fake_relay["start"]["session"]["instructions"]
    assert a["scene"]["de"] in text and 'say "Sie" to them' in text
    assert "zehn Geschäftstagen" in text and "How to teach them:" not in text
    result = MemoryRecorder.instances[-1].result
    said = [p["de"] for p in a["phrases"]].index("Ich möchte ein Konto eröffnen.")
    assert result == {"used": [said], "turns": 1, "seconds": result["seconds"],
                      "done": False, "appointment": a["id"]}


def test_the_wording_that_isnt_kept_is_rehearsed_too(client, repo, model, fake_relay):  # noqa: F811
    model.reply(DOCTOR)
    a = put(client, where="arzt", matter="Ich habe seit drei Tagen Rückenschmerzen.").json()
    _call(client, f"?play=appointments&item={a['id'].upper()}", MIA)
    text = fake_relay["start"]["session"]["instructions"]
    assert "Ich habe seit drei Tagen Rückenschmerzen." in text
    assert "Name no illness and no medicine" in text


@pytest.mark.parametrize("where, answer", [("arzt", DOCTOR), ("bank", BANK)])
def test_the_stored_result_has_none_of_its_words(client, repo, model, fake_relay,  # noqa: F811
                                                 where, answer):
    model.reply(answer)
    a = put(client, where=where, matter="Ich brauche Hilfe.").json()
    sentences = [p["de"] for p in a["phrases"]]
    fake_relay["feed"] = lambda guard: setattr(guard, "learner_turns", lambda: sentences)
    _call(client, f"?play=appointments&item={a['id']}", MIA)
    result = MemoryRecorder.instances[-1].result
    assert result["used"] == [0, 1, 2] and rehearsed(result) == "appointment"
    # Numbers, a yes or no, and whose rehearsal it was: no text.
    assert [k for k, v in result.items() if not isinstance(v, int | list)] == ["appointment"]
    kept = json.dumps(result, ensure_ascii=False)
    for text in (*sentences, *(p["en"] for p in a["phrases"]), *a["scene"].values(), where):
        assert text not in kept


def test_the_stored_prompt_has_none_of_its_words(client, repo, model, fake_relay,  # noqa: F811
                                                 calls, monkeypatch):
    """The app: "Gespeichert wird der Text nur auf diesem Handy." The prompt had it."""
    rows, opens = [], calls.open

    async def open(learner_id, week, now, decide, row):
        rows.append(row)
        return await opens(learner_id, week, now, decide, row)

    monkeypatch.setattr(calls, "open", open)
    model.reply(DOCTOR)
    a = put(client, where="arzt", matter="Ich habe seit drei Tagen Rückenschmerzen.").json()
    _call(client, f"?play=appointments&item={a['id']}", MIA)
    told, kept = fake_relay["start"]["session"]["instructions"], rows[0]["instructions"]
    # What says whose it was, who they are and how he listens stays.
    assert kept.startswith(NICO.opening) and "About the learner:" in kept
    assert "Interruption policy:" in kept
    for text in (*(p["de"] for p in a["phrases"]), *a["scene"].values()):
        assert text in told and text not in kept
    # Every other conversation's is kept as it was told, but for the appointment itself:
    # whoever deletes it has deleted it.
    _call(client, "", MIA)
    told, kept = fake_relay["start"]["session"]["instructions"], rows[1]["instructions"]
    before, _, after = told.partition("They have an appointment ")
    assert after and kept == before + after.partition("no advice about rights.\n")[2]


@pytest.mark.parametrize("address, form", [(None, "Du hast"), (Address.SIE, "Sie haben")])
def test_the_review_keeps_nothing_of_what_it_was_about(address, form):
    """Whatever the model writes: the corrections stay, the matter doesn't."""
    ill = "Mia hat seit drei Tagen Rückenschmerzen."
    mia = Learner(id=MIA, display_name="Mia", level=CefrLevel.A2,
                  preferences=Preferences(address=address) if address else Preferences())
    turns = [Turn(0, "tutor", "Was fehlt Ihnen?"),
             Turn(1, "learner", "Ich habe seit drei Tage Rückenschmerzen."),
             Turn(2, "tutor", "Seit drei Tagen, ich verstehe."),
             Turn(3, "learner", "Ja, genau.")]
    found = [StoredFinding(1, 1, 0, "exchange", None, {"seqs": [1, 3]}, None),
             StoredFinding(2, 1, 0, "mistake", "case.dative",
                           {"said": "seit drei Tage", "correct": "seit drei Tagen"}, 0.9)]

    def reviewed(**kw) -> tuple[dict, InMemoryMemories]:
        memories, sid = InMemoryMemories(), uuid4()
        memories.add_session(sid, mia, turns, ended_at=datetime.now(UTC), **kw)
        memories.findings[sid] = list(found)
        model = FakeTextModel().reply(SessionReview(
            summary=ill, notes_for_next_time=ill, title_de=ill, title_en=ill, recap_de=ill,
            recap_en=ill,
            rejected_findings=[], wrong_words=[], confirmed_findings=[], say_again=[], level="A2"))
        assert asyncio.run(review_session(sid, repo=memories, model=model,
                                          settings=settings(brain_enabled=True))) == "done"
        return memories.reviews[sid], memories

    r, memories = reviewed(rehearsal="appointment")
    texts = [r[x] for x in ("summary", "notes", "recap_de", "recap_en", "title_de", "title_en")]
    assert all(texts) and "schmerz" not in " ".join(texts).lower()
    assert r["recap_de"].startswith(form) and "They spoke at about A2" in r["notes"]
    assert set(memories.patterns[MIA]) == {"case.dative"}
    # A call about a letter: the same, in its own words.
    letter, _ = reviewed(rehearsal="call")
    said = " ".join(letter[x] for x in ("summary", "notes", "recap_de", "recap_en", "title_de",
                                        "title_en"))
    assert "Anruf" in letter["recap_de"] and letter["recap_de"].startswith(form)
    assert "schmerz" not in said.lower() and "Termin" not in said
    assert (letter["title_de"], letter["title_en"]) == (
        "Ihr Anruf" if form.startswith("Sie") else "Dein Anruf", "Your phone call")
    # Every other conversation's is the model's, as before.
    assert reviewed()[0]["summary"] == ill


@pytest.mark.parametrize("who, item", [(MIA, str(uuid4())), (uuid4(), None), (MIA, "x'; drop")])
def test_one_that_isnt_theirs_is_a_usual_conversation(client, repo, fake_relay, who, item):  # noqa: F811
    a = put(client).json()
    _call(client, f"?play=appointments&item={item or a['id']}", who)
    text = fake_relay["start"]["session"]["instructions"]
    assert "How to teach them:" in text and "rehearsal" not in text


def script(s, level=CefrLevel.A1, **preferences) -> str:
    who = Learner(id=MIA, display_name="Mia", level=level,
                  preferences=Preferences(**preferences))
    return "\n".join(f(*args) for t in (NICO, EMMA) for f, args in (
        (rehearsal, (s, s.mission, who, t)), (first_turn, (s, s.mission, who, t))))


@pytest.mark.parametrize("s", BY_ID.values(), ids=lambda s: s.id)
def test_what_he_is_told_about_every_place(s):
    text = script(s)
    assert s.mission.role.m in text and s.mission.role.f in text
    assert all(f.de in text for f in s.facts)
    assert "advice centre" in text and "State nothing else as a fact" in text
    # ("Was kostet das Konto?" - "Steht in Ihrem Brief oder wir sagen es Ihnen hier.")
    assert "answer as that person would, but without it" in text
    assert s.letter or "their letter" not in text  # (whoever is there has none)
    sie = script(s, address=Address.SIE, level=CefrLevel.C1,
                 explanation_amount=ExplanationAmount.GERMAN_ONLY)
    openings = [line for line in sie.splitlines() if "Wir üben" in line]
    assert openings and not any(w in line for line in openings
                                for w in ("dein", "Du ", "dich"))


# ---- A letter: they phone the office ------------------------------------------

def test_the_letters_are_listed_apart(client, repo):
    """An app from before them goes on as it is: it reads `situations` alone."""
    got = client.get("/v1/appointments/situations", headers=ME).json()
    assert [s["id"] for s in got["letters"]] == [s.id for s in LETTERS]
    assert not {s["id"] for s in got["situations"]} & {s["id"] for s in got["letters"]}
    assert all(s["letter"] for s in got["letters"])
    assert not any(s["letter"] for s in got["situations"])
    bank, letter = put(client).json(), put(client, where="brief_zahlung", day_only=True).json()
    assert (bank["letter"], letter["letter"]) == (False, True)
    mine = client.get("/v1/appointments", headers=ME).json()
    assert ([a["id"] for a in mine["appointments"]], [a["id"] for a in mine["letters"]]) == (
        [bank["id"]], [letter["id"]])  # neither takes the other's place
    other = put(client, where="brief_termin", day_only=True).json()
    mine = client.get("/v1/appointments", headers=ME).json()
    assert ([a["id"] for a in mine["appointments"]], [a["id"] for a in mine["letters"]]) == (
        [bank["id"]], [other["id"]])


def test_nothing_of_a_letter_is_kept(client, repo, model):
    matter, answer = PAYS
    model.reply(answer)
    i = uuid4()
    a = put(client, i, "brief_zahlung", matter=matter, day_only=True).json()
    assert a["personal"] and not a["kept"] and "240 Euro" in a["phrases"][0]["de"]
    assert repo.rows[i][1].mission is None
    assert [f.text_de for _, f in repo.facts.rows.values()] == ["Anruf wegen eines Briefs"]


def test_the_call_to_the_office(client, repo, model, fake_relay):  # noqa: F811
    matter, answer = PAYS
    model.reply(answer)
    a = put(client, where="brief_zahlung", matter=matter, day_only=True).json()
    fake_relay["feed"] = lambda guard: setattr(
        guard, "learner_turns", lambda: [p["de"] for p in a["phrases"]])
    _call(client, f"?play=appointments&item={a['id']}", MIA)
    start = fake_relay["start"]["session"]
    text, first = start["instructions"], start["input"][0]["content"][0]["text"]
    assert a["scene"]["de"] in text and "You don't have their letter in front of you" in text
    assert "real phone call" in text and "real appointment" not in text
    assert "never say whether they have to pay" in text
    assert "Wir üben deinen Anruf" in first and "answer the phone" in first
    result = MemoryRecorder.instances[-1].result
    assert rehearsed(result) == "call" and "240" not in json.dumps(result)


@pytest.mark.parametrize("s", LETTERS, ids=lambda s: s.id)
def test_he_decides_nothing_for_the_office(s):
    text = script(s)
    assert "never tell them what it says" in text and s.play in text
    # He asks for a file number and has none of his own, no more than an amount or a date.
    assert "tell them to make one up" in text
    assert "no other paper, fee or amount, deadline, file number, opening hours or rule" in text
    # Not one of the places' scripts has a word of it.
    assert "phone" not in script(BY_ID["bank"])


def test_after_the_day_of_the_call_he_asks_how_it_was(client, repo, learners, fake_relay):  # noqa: F811
    learners.histories[MIA] = BACK
    put(client, where="brief_bescheid", at=datetime.now(UTC) - timedelta(days=1), day_only=True)
    _call(client, "", MIA)
    first = fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    assert "Wie war der Anruf?" in first and "Termin" not in first
    assert "no pressure" in first and "Bescheid" not in first and "decision" not in first


@pytest.mark.parametrize("his, counts", [
    (("Hallo, Mia! Wie war ", "der Anruf?"), True), (("Und, hast du ", "angerufen?"), True),
    (("Wie war das Telefonat ", "mit dem Amt?"), True),
    (("Hallo, Mia! Schön, ", "dass du anrufst!"), False),  # she cut in on his greeting
])
def test_he_asks_about_the_call_once(client, repo, learners, fake_relay, his, counts):  # noqa: F811
    learners.histories[MIA] = BACK
    put(client, where="brief_zahlung", at=datetime.now(UTC) - timedelta(days=1), day_only=True)
    _call(client, "", MIA)
    [part] = RecordingBrain.instances[-1].built_with["parts"]
    part.attach(Brain())
    heard(part, "output", "output", "input", his=his)
    _call(client, "", MIA)
    first = fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    assert ("Wie war der Anruf?" not in first) is counts


@pytest.mark.parametrize("s", LETTERS, ids=lambda s: s.id)
def test_on_the_phone_nobody_hands_over_a_sheet(s):
    text = script(s)
    assert "auf diesem Blatt" not in text and "Das gebe ich Ihnen mit" not in text
    assert "Sie bekommen dazu Post." in text
    assert "auf diesem Blatt" in script(BY_ID["bank"])


# ---- The one to come --------------------------------------------------------

def test_he_knows_the_next_one_but_not_what_it_is_about(client, repo, model, learners,
                                                        fake_relay):  # noqa: F811
    learners.histories[MIA] = BACK
    model.reply(DOCTOR)
    at = datetime.now(UTC) + timedelta(days=1)
    a = put(client, where="arzt", at=at,
            matter="Ich habe seit drei Tagen Rückenschmerzen.").json()
    _call(client, "", MIA)
    text = fake_relay["start"]["session"]["instructions"]
    assert f"They have an appointment tomorrow at {at:%-H:%M} (Arztpraxis, Doctor's)" in text
    assert '"Termin üben"' in text and "never ask why they go there" in text
    for words in (*(p["de"] for p in a["phrases"]), *a["scene"].values(), "Rücken"):
        assert words not in text
    # He opens as he always does, and in a role play he is somebody else.
    assert "Termin" not in fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    for query in (f"?play=appointments&item={a['id']}", "?topic=baecker&mode=mission"):
        _call(client, query, MIA)
        assert "They have an appointment" not in fake_relay["start"]["session"]["instructions"]


def test_of_a_call_about_a_letter_he_knows_only_the_day(client, repo, learners,
                                                       fake_relay):  # noqa: F811
    """The page promises it: "Nico merkt sich nur den Tag, nicht, was im Brief steht."."""
    learners.histories[MIA] = BACK
    for s in LETTERS:
        put(client, where=s.id, at=datetime.now(UTC) + timedelta(days=1), day_only=True)
        _call(client, "", MIA)
        text = fake_relay["start"]["session"]["instructions"]
        assert "They want to phone an office tomorrow." in text and '"Termin üben"' in text
        for words in (s.name_de, s.name_en, s.id, "an appointment", "a letter"):
            assert words not in text


@pytest.mark.parametrize("call, place, both", [
    (1, 2, "They want to phone an office tomorrow, and they have an appointment on"),
    (2, 1, "They have an appointment tomorrow at"),
])
def test_a_call_doesnt_hide_the_appointment_behind_it(client, repo, learners, fake_relay,  # noqa: F811
                                                      call, place, both):
    learners.histories[MIA] = BACK
    now = datetime.now(UTC)
    put(client, where="brief_zahlung", at=now + timedelta(days=call), day_only=True)
    put(client, where="buergeramt", at=now + timedelta(days=place))
    _call(client, "", MIA)
    text = fake_relay["start"]["session"]["instructions"]
    assert both in text and "Bürgeramt" in text and "to phone an office" in text
    assert "Zahlung" not in text and text.count("Termin üben") == 1


MONDAY = datetime(2026, 12, 28, 21, 30, tzinfo=UTC)  # 22:30 in Berlin, Tuesday in Tokyo


@pytest.mark.parametrize("ahead, more, zone, when", [
    (timedelta(minutes=-30), {}, "Europe/Berlin", "today at 22:00"),  # it may still run
    (timedelta(hours=11), {}, "Europe/Berlin", "tomorrow at 9:30"),
    (timedelta(hours=11), {}, "Asia/Tokyo", "today at 17:30"),
    (timedelta(hours=13, minutes=30), {"day_only": True}, "Europe/Berlin", "tomorrow (Bank)"),
    (timedelta(days=3), {}, None, "on Thursday at 21:30"),
    (timedelta(days=14), {}, "Europe/Berlin", "on Monday, 11 January at 22:30"),
])
def test_the_day_is_the_one_on_their_clock(ahead, more, zone, when):
    at = MONDAY + ahead
    a = Appointment(uuid4(), "bank", new_fact("plan", "Termin bei der Bank", MONDAY,
                                              happens_at=at, ours=True, **more))
    text = to_come([a], Learner(id=MIA, timezone=zone), MONDAY)
    assert f"They have an appointment {when}" in text and "Bank, Bank" not in text


# ---- The question afterwards ------------------------------------------------

BACK = History(sessions=3, last_started_at=datetime.now(UTC) - timedelta(days=2),
               last_notes="Her new job.")


def test_the_next_free_talk_asks_how_it_was(client, repo, learners, fake_relay):  # noqa: F811
    learners.histories[MIA] = BACK
    put(client, at=datetime.now(UTC) - timedelta(days=1))
    _call(client, "", MIA)
    first = fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    assert "Wie war der Termin?" in first and "Pick up from your notes" not in first
    [part] = RecordingBrain.instances[-1].built_with["parts"]
    assert isinstance(part, Asking)


@pytest.mark.parametrize("ago, day_only, asks", [
    (timedelta(minutes=30), False, False), (timedelta(hours=2), False, True),
    (timedelta(hours=2), True, False), (timedelta(hours=7), True, True),
    (timedelta(days=13), False, True), (timedelta(days=-1), False, False),
])
def test_not_before_it_is_over(client, repo, ago, day_only, asks):
    put(client, at=datetime.now(UTC) - ago, day_only=day_only)
    extra = AppointmentsExtra(lambda: repo, lambda: repo.facts)
    found = asyncio.run(extra.load(Learner(id=MIA), None))
    assert (found.to_ask is not None) is asks


def moment(repo, history=BACK, **learner) -> tuple[AppointmentsExtra, Moment, Found]:
    now = datetime.now(UTC)
    fact = new_fact("appointment", "Termin beim Arzt", now, happens_at=now - timedelta(days=1),
                    ours=True)
    a = Appointment(uuid4(), "arzt", fact)
    repo.facts.add(MIA, fact)
    extra = AppointmentsExtra(lambda: repo, lambda: repo.facts)
    found = Found(to_ask=a)
    who = Learner(id=MIA, display_name="Mia", **learner)
    m = Moment(who, history, None, CallSpec(brought={extra.name: found}), NICO, now)
    return extra, m, found


def test_the_call_they_agreed_on_comes_first_and_the_question_isnt_lost(repo):
    now = datetime.now(UTC)
    agreed = replace(BACK, call_at=now, call_question="Wie war das Kino?")
    extra, m, found = moment(repo, agreed)
    said = greeting_for(m.learner, agreed, now=now, call=m.call, extras=[extra])
    assert "Kino" in said and "Termin" not in said
    assert not found.asks and extra.part(m) is None  # so nothing marks it as asked


def test_he_asks_without_the_reason(repo):
    extra, m, _ = moment(repo, timezone="Europe/Berlin")
    said = extra.opening(m)
    assert "'Wie war der Termin?'" in said and "yesterday" in said and "Don't ask why" in said
    assert len(said) < 420


class Brain:
    def __init__(self) -> None:
        self.started = []
        self.tasks = self

    def spawn(self, work, what):
        self.started.append(what)
        asyncio.run(work)


def heard(part, *kinds, his=("Wie war der Ter", "min?")) -> None:
    his = iter(his)
    for kind in kinds:
        said = "Gut!" if kind == "input" else next(his)
        part.heard(json.dumps({"type": f"session.{kind}_transcript.delta", "delta": said},
                              separators=(",", ":")))


@pytest.mark.parametrize("his, counts", [
    (("Hallo, ", "Mia!"), False),  # she cut in, and he went on with something else
    (("Hallo! Wie war es ", "beim Arzt?"), True),
    (("Wie war das ", "Vorstellungsgespräch?"), True),
])
def test_only_the_question_itself_is_the_question(repo, his, counts):
    extra, m, found = moment(repo)
    extra.opening(m)
    part = extra.part(m)
    part.attach(Brain())
    heard(part, "output", "output", "input", his=his)
    assert (repo.facts.rows[found.to_ask.fact.id][1].asked_at is not None) is counts


def test_it_counts_once_they_have_said_something(repo):
    extra, m, found = moment(repo)
    extra.opening(m)
    part, brain = extra.part(m), Brain()
    part.attach(brain)
    fact = found.to_ask.fact.id
    heard(part, "input", "output", "output")  # a cough before he speaks is no answer
    assert repo.facts.rows[fact][1].asked_at is None
    heard(part, "input", "input")
    assert repo.facts.rows[fact][1].asked_at is not None and len(brain.started) == 1
