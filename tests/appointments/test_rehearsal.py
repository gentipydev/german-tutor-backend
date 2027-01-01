"""The learner's own appointment from the app to the call: made, changed,
deleted, rehearsed with the tutor, and asked about once afterwards."""

import asyncio
import itertools
import json
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api.routes.appointments import get_appointments_model
from app.appointments.check import LONGEST, LONGEST_OTHER
from app.appointments.extra import AppointmentsExtra, Asking, Found
from app.appointments.kept import rehearsed
from app.appointments.models import Appointment
from app.appointments.personal import Tries, Wordings, get_tries, get_wordings
from app.appointments.repository import InMemoryAppointments, get_appointments
from app.appointments.script import ROUNDS, first_turn, rehearsal, surprising, to_come
from app.appointments.situations import (
    BY_ID,
    LETTERS,
    PEOPLE,
    REASONS,
    SITUATIONS,
    SURPRISES,
    every,
    named,
)
from app.appointments.sound import clip_name
from app.brain.repository import InMemoryMemories, StoredFinding
from app.brain.review import SessionReview, review_session
from app.core.config import get_settings
from app.facts.models import new_fact
from app.learners.schemas import Address, CefrLevel, ExplanationAmount, History, Learner, Preferences
from app.live.call import CallSpec
from app.live.extras import Moment, get_extras
from app.main import app
from app.sessions.transcript import Turn
from app.topics.schemas import Example, Phrase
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


def test_everything_of_a_reason_comes_with_its_place(client, repo):
    got = client.get("/v1/appointments/situations", headers=ME).json()
    assert got["rounds"] == 3
    for s, out in zip((*SITUATIONS, *LETTERS), (*got["situations"], *got["letters"]),
                      strict=True):
        assert out["private"] is s.sensitive
        assert [r["id"] for r in out["reasons"]] == [r.reason for r in REASONS[s.id]]
        assert (out["general"]["id"], out["general"]["matter"]) == ("general", None)
        # What an app from before reads fits whatever was chosen.
        assert out["matters"] == [r["matter"] for r in out["reasons"]]
        for old, new in (("facts", "facts"), ("situation", "scene")):
            assert out[old] == out["general"][new]
        for r, reason in zip((*out["reasons"], out["general"]), every(s.id), strict=True):
            assert [p["de"] for p in r["phrases"]] == [p.de for p in reason.mission.phrases]
            assert all(p["other"] for p in r["phrases"]) and len(r["questions"]) == 5
            assert all(q["short"]["de"] and q["full"]["en"] for q in r["questions"])
            assert len(r["papers"]) == len(reason.papers) and r["first_words"]["de"]
            assert [n["number"] for n in r["numbers"]] == [n.number for n in reason.numbers]
            assert bool(r["ask_first"]) is reason.ask_first
            # How he plays it isn't theirs to read.
            assert reason.play not in str(r) or not reason.play


def test_every_sentence_comes_with_the_name_of_its_recording(client, repo, model):
    got = client.get("/v1/appointments/situations", headers=ME).json()
    office = got["situations"][0]
    assert office["other_names"] == ["Bürgerbüro", "Einwohnermeldeamt"]
    reasons = [r for p in (*got["situations"], *got["letters"])
               for r in (*p["reasons"], p["general"])]
    said = [x for r in reasons for x in (*r["questions"], *r["phrases"])]
    day = got["day"]
    assert day["show"]["de"] == "Ich lerne Deutsch. Bitte sprechen Sie langsam."
    assert len(day["not_understood"]) == len(day["not_understood_phone"]) == 4
    for x in (*said, day["show"], day["phone_hello"], *day["not_understood"]):
        assert x["sound"] == clip_name(x["de"])
    # Their own appointment's, too: also the ready ones among those the model wrote.
    a = put(client, matter="Ich möchte ein Konto eröffnen.").json()
    assert [p["sound"] for p in a["phrases"]] == [clip_name(p["de"]) for p in a["phrases"]]


@pytest.mark.parametrize("s", [s for p in BY_ID for s in REASONS[p]],
                         ids=lambda s: f"{s.id}.{s.reason}")
def test_an_offered_reason_is_ready_at_once(client, repo, model, fake_relay, s):  # noqa: F811
    """The app of today sends the words that were tapped, and nothing else. No model is
    asked, and the scene, the sentences and the facts are the ones of that reason."""
    i = uuid4()
    for matter in (de for de, _ in s.matters):
        a = put(client, i, s.id, matter=matter).json()
        assert (a["reason"], a["personal"], a["kept"]) == (s.reason, True, not s.sensitive)
        assert [p["de"] for p in a["phrases"]] == [p.de for p in s.mission.phrases]
    assert model.calls == [] and (repo.rows[i][1].mission is None) is s.sensitive
    for tutor, address in ((NICO, Address.DU), (EMMA, Address.SIE)):
        _call(client, f"?play=appointments&item={i}&tutor={tutor.id}", MIA)
        start = fake_relay["start"]["session"]
        first = start["input"][0]["content"][0]["text"]
        opening = getattr(s.mission.opening, "f" if tutor is EMMA else "m")
        assert f'"{opening}"' in first and f'"{s.first_words.de}"' in first
        assert all((f.de in start["instructions"]) == (not f.tip) for f in s.facts)


def test_before_a_rehearsal_the_app_of_today_brings_an_offered_reason_again(client, repo, model):
    """Where nothing of it is kept: with the wording it has, but without its reason."""
    i, tapped = uuid4(), named("arzt", "rezept").matters[0][0]
    a = put(client, i, "arzt", matter=tapped).json()
    assert (a["reason"], a["kept"]) == ("rezept", False)
    repo.held.put(i, None)  # the server started anew
    assert client.get("/v1/appointments", headers=ME).json()["appointments"][0]["reason"] == (
        "general")
    again = put(client, i, "arzt", at=datetime.fromisoformat(a["at"]), matter=tapped,
                wording={"scene": a["scene"], "phrases": a["phrases"]}).json()
    assert again == a and model.calls == []


def test_in_their_own_words(client, repo, model):
    model.reply(BANK)
    i = uuid4()
    a = put(client, i, matter="Konto eröffnen, ich bin neu in Deutschland").json()
    assert a["personal"] and a["kept"] and a["id"] == str(i)
    assert a["reason"] == "konto_eroeffnen"  # the one that comes nearest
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
    assert not a["personal"] and a["reason"] == "general"
    assert a["phrases"][0]["de"] == BY_ID["arzt"].mission.phrases[0].de


def test_the_phone_brings_its_three_sentences_back(client, repo, model):
    model.reply(DOCTOR)
    i, matter = uuid4(), "Ich habe seit drei Tagen Rückenschmerzen."
    a = put(client, i, "arzt", matter=matter).json()
    assert a["reason"] == "schmerzen"
    repo.held.put(i, None)  # the server started anew
    wording = {"scene": a["scene"], "phrases": a["phrases"], "reason": a["reason"]}
    again = put(client, i, "arzt", at=datetime.fromisoformat(a["at"]), matter=matter,
                wording=wording).json()
    assert again == a and len(model.calls) == 1  # no model was asked again
    # An app from before doesn't say which reason it was: while we hold the wording we know.
    del wording["reason"]
    again = put(client, i, "arzt", at=datetime.fromisoformat(a["at"]), matter=matter,
                wording=wording).json()
    assert again == a and len(model.calls) == 1
    # What a phone sends is checked as a model's words are.
    model.reply(DOCTOR)
    wording["phrases"][0]["de"] = "Ich habe Anspruch auf Antibiotika."
    b = put(client, i, "arzt", matter=matter, wording=wording).json()
    assert "Anspruch" not in str(b) and len(model.calls) == 2


@pytest.mark.parametrize("sentences, reason", [
    # Two sentences of ours beside one of their own.
    (["Mein Rücken tut weh.", "Hier tut es weh.", "Muss ich noch einmal kommen?"], "schmerzen"),
    # One that two reasons share, and one that none has.
    (["Mein Rücken tut weh.", "Muss ich noch einmal kommen?", "Darf ich sitzen?"], "general"),
    (["Mein Rücken tut weh.", "Darf ich sitzen?", "Darf ich liegen?"], "general"),
])
def test_a_wording_without_its_reason_finds_the_nearest_one(client, repo, model, sentences,
                                                            reason):
    """From an app of today, after the server started anew."""
    wording = {"scene": {"de": "Du bist beim Arzt, weil dein Rücken weh tut.", "en": "…"},
               "phrases": [{"de": s, "en": "…"} for s in sentences]}
    a = put(client, where="arzt", matter="Mein Rücken tut weh. Darf ich sitzen oder liegen?",
            wording=wording).json()
    assert model.calls == [] and [p["de"] for p in a["phrases"]] == sentences
    assert a["reason"] == reason


def test_without_a_model_there_is_still_a_rehearsal(client, repo, model):
    model.reply(made_up(phrase="Ich habe Anspruch auf ein Konto.")).reply(error=TimeoutError())
    a = put(client, matter="Konto eröffnen").json()
    assert (a["personal"], a["reason"]) == (False, "general")
    assert a["phrases"][0]["de"] == BY_ID["bank"].mission.phrases[0].de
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
                      "done": False, "appointment": a["id"], "round": 1}


@pytest.fixture
def opened(calls, monkeypatch) -> list[dict]:
    """The rows of `tutor_sessions` as a call writes them when it starts."""
    rows, opens = [], calls.open

    async def open(learner_id, week, now, decide, row):
        rows.append(row)
        return await opens(learner_id, week, now, decide, row)

    monkeypatch.setattr(calls, "open", open)
    return rows


@pytest.mark.parametrize("round", [1, 2, 3])
@pytest.mark.parametrize("where, more", [("bank", set()), ("kita", {"child", "child_age"}),
                                         ("brief_zahlung", {"file"})])
def test_the_round_they_asked_for(client, repo, fake_relay, opened, where, more,  # noqa: F811
                                  round):
    a = put(client, where=where, matter=REASONS[where][0].matters[0][0]).json()
    sent = _call(client, f"?play=appointments&item={a['id']}&round={round}&can=scene,no_play", MIA)
    told = fake_relay["start"]["session"]["instructions"]
    scene = next(e for e in sent if e["type"] == "call.scene")
    # After what the app has always been told first, and before he speaks.
    assert [e["type"] for e in sent] == ["call.limits", "call.scene", "session.started"]
    who = scene["person"]
    assert scene["round"] == round
    assert set(who) == {"first", "family", "born", "address", "phone"} | more
    assert all(str(v) in told for v in who.values())
    # As the app shows it, so he plays it.
    assert ("give two answers to choose from" in told or "offer two answers" in told) == (
        round == 1)
    result = MemoryRecorder.instances[-1].result
    assert (result["round"], result["appointment"]) == (round, a["id"])
    row = opened[0]["mission_result"]
    assert row == {"appointment": a["id"], "round": round, "begun": True} | (
        {"letter": True} if where.startswith("brief") else {})


def test_another_person_in_each_round(client, repo, fake_relay):  # noqa: F811
    a = put(client).json()
    names = {next(e for e in _call(client, f"?play=appointments&item={a['id']}&round={r}&can=scene",
                                   MIA) if e["type"] == "call.scene")["person"]["family"]
             for r in (1, 2, 3)}
    assert len(names) == 3


@pytest.mark.parametrize("query", ["", "&round=0", "&round=9", "&can=call"])
def test_the_app_of_today_gets_the_first_round(client, repo, fake_relay, query):  # noqa: F811
    """It knows no rounds and can't show whom the learner plays."""
    a = put(client).json()
    sent = _call(client, f"?play=appointments&item={a['id']}{query}", MIA)
    assert [e["type"] for e in sent] == ["call.limits", "session.started"]
    told = fake_relay["start"]["session"]["instructions"]
    assert "Ask for no real personal details" in told and "made up, shown" not in told
    assert MemoryRecorder.instances[-1].result["round"] == 1
    # But the scene comes to its end by itself there, too.
    assert fake_relay["guard"]._scene is not None


def test_a_round_that_came_to_its_end_is_done(client, repo, fake_relay):  # noqa: F811
    a = put(client, matter="Ein Konto eröffnen").json()
    says = ["Ich möchte ein Konto eröffnen.", "Kim Zöllner.", "Danke, auf Wiedersehen!"]

    def feed(over):
        def play(guard):
            guard.learner_turns = lambda: says
            guard._scene.over = over
        return play

    for over in (False, True):
        fake_relay["feed"] = feed(over)
        _call(client, f"?play=appointments&item={a['id']}", MIA)
        result = MemoryRecorder.instances[-1].result
        assert result["seconds"] < 60 and result["done"] is over


# ---- Without the appointment ------------------------------------------------

@pytest.mark.parametrize("query", [
    f"play=appointments&item={uuid4()}",  # deleted, or not sent yet
    "play=appointments",
    "play=exam&item=dtz.1",  # another feature's, which this server doesn't have
])
def test_no_ordinary_talk_starts_in_its_place(client, repo, fake_relay, opened, query):  # noqa: F811
    """An app that can say so is told, and nothing starts: no row, no minute, no tutor.
    An older one takes any refusal for "your minutes are used up"."""
    sent = _call(client, f"?{query}&can=no_play", MIA)
    assert sent == [{"type": "call.refused", "reason": "play"}]
    assert not opened and "start" not in fake_relay and not MemoryRecorder.instances
    assert _call(client, f"?{query}", MIA)[-1]["type"] == "session.started"
    assert "How to teach them:" in fake_relay["start"]["session"]["instructions"]


def test_every_other_talk_starts_as_before_in_the_new_app(client, repo, fake_relay):  # noqa: F811
    for query in ("?can=no_play,scene", "?topic=baecker&mode=mission&can=no_play,scene"):
        assert _call(client, query, MIA)[-1]["type"] == "session.started"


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
                                                 opened):
    """The app: "Gespeichert wird der Text nur auf diesem Handy." The prompt had it."""
    rows = opened
    model.reply(DOCTOR)
    a = put(client, where="arzt", matter="Ich habe seit drei Tagen Rückenschmerzen.").json()
    _call(client, f"?play=appointments&item={a['id']}", MIA)
    told, kept = fake_relay["start"]["session"]["instructions"], rows[0]["instructions"]
    # What says whose it was, who they are and how he listens stays.
    assert kept.startswith(NICO.opening) and "About the learner:" in kept
    assert "Interruption policy:" in kept
    for text in (*(p["de"] for p in a["phrases"]), a["scene"]["de"]):
        assert text in told and text not in kept
    assert "Rücken" not in kept and "hurt" not in kept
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
                           {"said": "seit drei Tage", "correct": "seit drei Tagen"}, 0.9),
             StoredFinding(3, 1, 0, "word", None, {
                 "lemma": "Rückenschmerzen", "pos": "noun", "article": "die",
                 "gloss": "back pain", "source": "taught"}, None)]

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
    # The word is in their notebook, and he doesn't bring it up: as the database has it.
    def remembered(m: InMemoryMemories):
        return asyncio.run(m.load(MIA))

    assert ([w.lemma for w in remembered(memories).words], remembered(memories).word_count) == (
        [], 1)
    # A call about a letter: the same, in its own words.
    letter, _ = reviewed(rehearsal="call")
    said = " ".join(letter[x] for x in ("summary", "notes", "recap_de", "recap_en", "title_de",
                                        "title_en"))
    assert "Anruf" in letter["recap_de"] and letter["recap_de"].startswith(form)
    assert "schmerz" not in said.lower() and "Termin" not in said
    assert (letter["title_de"], letter["title_en"]) == (
        "Ihr Anruf" if form.startswith("Sie") else "Dein Anruf", "Your phone call")
    # Every other conversation's is the model's, as before.
    r, memories = reviewed()
    assert r["summary"] == ill
    assert [w.lemma for w in remembered(memories).words] == ["Rückenschmerzen"]


@pytest.mark.parametrize("who, item", [(MIA, str(uuid4())), (uuid4(), None), (MIA, "x'; drop")])
def test_one_that_isnt_theirs_is_a_usual_conversation(client, repo, fake_relay, who, item):  # noqa: F811
    a = put(client).json()
    _call(client, f"?play=appointments&item={item or a['id']}", who)
    text = fake_relay["start"]["session"]["instructions"]
    assert "How to teach them:" in text and "rehearsal" not in text


ALL = [s for p in BY_ID for s in every(p)]
each = pytest.mark.parametrize("s", ALL, ids=lambda s: f"{s.id}.{s.reason}")


def script(s, level=CefrLevel.A1, tutors=(NICO, EMMA), round=1, person=None, mission=None,
           **preferences) -> str:
    who = Learner(id=MIA, display_name="Mia", level=level, explanation_language="en",
                  preferences=Preferences(**preferences))
    return "\n".join(
        rehearsal(s, mission or s.mission, who, t, round=round, person=person)
        + first_turn(s, who, t) for t in tutors)


def test_a_tip_is_for_the_learner_alone(client, repo):
    """What to do before they go stands on their page, and never among what he may say: the
    person he plays would send them from his own office to the office."""
    page = client.get("/v1/appointments/situations", headers=ME).json()
    shown = {f["de"] for p in page["situations"] + page["letters"]
             for r in [*p["reasons"], p["general"]] for f in r["facts"]}
    tips = {f.de for s in ALL for f in s.facts if f.tip}
    assert "Frag am Ende, wann du eine Antwort bekommst." in tips and tips <= shown
    his = {f.de for s in ALL for f in s.facts if not f.tip}
    assert not [f for f in his if re.search(r"\b[Ff]rag (einfach|das Amt|die Praxis|am Ende)", f)]


@each
def test_what_he_is_told_about_every_reason(s):
    text = script(s)
    assert s.mission.role.m in text and s.mission.role.f in text
    assert all((f.de in text) == (not f.tip) for f in s.facts)
    assert all(q.de in text for q in s.questions)
    assert "State nothing else as a fact" in text and "Only when they ask for one, say" in text
    # Their rights are nothing the one he plays could answer: he says so as himself.
    assert '"Kurz als Nico: Das kann ich nicht beantworten.' in text and "Beratungsstelle" in text
    # What they ask comes before what he still wants to ask, and their sentences stay theirs.
    assert "When they ask or want something, react to that first" in text
    assert "theirs to say, never yours, not even as a question" in text
    assert s.letter or "their letter" not in text  # (whoever is there has none)
    # The papers, but not where the office decides case by case what it needs, nor in an
    # interview: "Bringen Sie bitte die Einladung mit" comes too late there.
    named_there = all(p.de in text for p in s.papers) and "Papers people bring" in text
    assert named_there is (not s.letter and s.id != "vorstellungsgespraech"
                           and "Name no paper" not in s.play and bool(s.papers))
    # On the phone they may ask where to send what is missing: the address is no secret.
    assert ('"Die Adresse steht in unserem Brief."' in text) is s.letter
    # At the doctor's, the reception too, danger to life ends the game.
    assert ("stop playing and name 112" in text) is (s.id == "arzt")
    # He begins as people there do, not with "what can I do for you?" to an applicant.
    assert f'"{s.first_words.de}"' in text and "ask what you can do for them" not in text


@each
@pytest.mark.parametrize("address", Address)
def test_he_opens_with_the_very_sentence_we_wrote(s, address):
    """In the tutor's form and in the learner's, once: as his first turn."""
    for t in (NICO, EMMA):
        both = s.opening_sie if address == Address.SIE else s.mission.opening
        text = script(s, tutors=(t,), address=address)
        assert text.count(f'"{both.f if t is EMMA else both.m}"') == 1
        openings = [line for line in text.splitlines() if "Wir üben" in line]
        assert len(openings) == 1
        if address == Address.SIE:
            assert not any(re.search(r"\b(?:du|dich|dir|dein\w*)\b", line, re.IGNORECASE)
                           for line in openings)


# ---- The three rounds ---------------------------------------------------------

SLOW, NORMAL, REAL = 1, 2, 3


def test_how_he_speaks_in_each_round():
    s = named("buergeramt", "wohnung_anmelden")
    slow, normal, real = (
        script(s, round=r, explanation_amount=ExplanationAmount.WHEN_STUCK) for r in ROUNDS)
    assert "slowly and simply" in slow and "two answers to choose from" in slow
    assert "at the normal speed for their level" in normal and "more simply" in normal
    assert "friendly and quick" in real and "only repeat your last sentence" in real
    assert "never say what they could say" in real
    for text in (normal, real):
        assert "slowly and simply" not in text and "two answers" not in text
    # The language they asked for helps in the first two; there nobody speaks it.
    for text in (slow, normal):
        assert "use English only when they are stuck" in text
    assert "English" not in real and "only German" in real


@pytest.mark.parametrize("level", CefrLevel)
def test_from_b1_on_the_first_round_is_not_slow_either(level):
    s, early = BY_ID["bank"], level in (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2)
    text = script(s, level)
    assert ("slowly and simply" in text) is early
    assert ("Ask once more about something they have said." in text) is not early
    assert ("Expect short whole sentences" in text) is (level == CefrLevel.A2)


@each
def test_the_second_round_asks_in_another_order(s):
    def order(text):
        return sorted(s.questions, key=lambda q: text.index(f'"{q.de}"'))
    assert order(script(s)) == list(s.questions) == order(script(s, round=REAL))
    assert order(script(s, round=NORMAL)) == list(s.second) != list(s.questions)
    # What closes a talk still closes it.
    last = s.questions[-1].de
    if last.startswith(("Kann ich sonst noch", "Haben Sie noch Fragen")):
        assert s.second[-1].de == last


@each
def test_there_is_a_surprise_for_each_and_his_script_holds_none(s):
    """The guard brings it in between, once (test_scene_end.py)."""
    assert any(x.is_for(s) for x in SURPRISES)
    for x, tutor in itertools.product(SURPRISES, (NICO, EMMA)):
        both, told = x.phone if s.letter else x.de, surprising(x, s, tutor)
        said = both.m if tutor is NICO else both.f
        assert f'exactly this and nothing else: "{said}"' in told
        assert "if they say goodbye, or if somebody may really be in danger" in told
        assert told.endswith(x.then or "go on where you were.")
        assert not any(said in script(s, round=r) for r in ROUNDS)


def test_the_colleague_who_takes_over_has_his_voice():
    """With Nico it is a man, and he says hello, so nobody wonders who is speaking now."""
    colleague = next(x for x in SURPRISES if "Kollegin" in x.de.f)
    for s, words in ((BY_ID["bank"], colleague.de), (BY_ID["brief_zahlung"], colleague.phone)):
        assert "meine Kollegin." in words.f and "mein Kollege." in words.m
        for tutor in (NICO, EMMA):
            assert "begin with “Guten Tag, ich helfe Ihnen jetzt weiter.”" in surprising(
                colleague, s, tutor)
    others = [x for x in SURPRISES if x is not colleague]
    assert all(b.m == b.f for x in others for b in (x.de, x.phone))


@pytest.mark.parametrize("round", ROUNDS)
def test_only_the_third_round_has_one(round):
    now, bank = datetime.now(UTC), BY_ID["bank"]
    a = Appointment(uuid4(), "bank", new_fact("plan", "Termin bei der Bank", now, happens_at=now))
    extra = AppointmentsExtra(one_of=lambda fits: fits[-1])
    call = CallSpec(brought={extra.name: Found(to_play=a)}, round=round)
    scene = extra.play(Moment(Learner(id=MIA), History(), None, call, NICO, now), str(a.id)).scene
    last = [x for x in SURPRISES if x.is_for(bank)][-1]
    assert scene.surprise == (surprising(last, bank, NICO) if round == REAL else None)


@each
def test_he_has_the_invented_name_spelt(s):
    for p in PEOPLE:
        text = script(s, person=p)
        assert f"{p.first} {p.family}, born {p.born}, {p.address}, phone {p.phone}" in text
        assert "After their first answer ask for the family name alone: have it spelt" in text
        assert "never say or spell it for them" in text
        assert "If they say another name, take it" in text
        # The number on their letter is that person's; a place has none of it.
        assert (f"file number {p.file}" in text) is s.letter
        assert (f"child {p.child}, {p.child_age} years old" in text) is (s.id == "kita")
        assert "make one up" not in text
    assert "an invented answer is fine" in script(s)  # their app shows them nobody


@each
def test_his_whole_script_stays_short(s):
    """Also with sentences of their own that are as long as the check allows."""
    for level in CefrLevel:
        words = " ".join(["Bescheid"] * (LONGEST.get(level, LONGEST_OTHER) - 1))[:76]
        long = s.mission.model_copy(update={
            "situation": Example(de=" ".join(["Wohnen"] * 20) + ".", en="…"),
            "phrases": [Phrase(de=f"{n} {words}.", en="…") for n in range(3)]})
        for amount in ExplanationAmount:
            who = Learner(id=MIA, level=level, explanation_language="pt", preferences=Preferences(
                address=Address.SIE, explanation_amount=amount))
            for r in ROUNDS:
                text = rehearsal(s, long, who, EMMA, round=r, person=PEOPLE[2])
                assert len(text) < 3600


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
    # ("240" can stand in a random id.)
    assert rehearsed(result) == "call"
    assert "240" not in json.dumps({**result, "appointment": None})


@pytest.mark.parametrize("s", [s for s in ALL if s.letter], ids=lambda s: f"{s.id}.{s.reason}")
def test_he_decides_nothing_for_the_office(s):
    text = script(s)
    assert "never tell them what it says" in text and s.play in text
    # He asks for a file number and has none of his own, no more than an amount or a date.
    assert "tell them to make one up" in text
    assert ("no other paper, price, fee or amount, deadline, file number, opening hours or rule"
            in text)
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


@pytest.mark.parametrize("s", [s for s in ALL if s.letter], ids=lambda s: f"{s.id}.{s.reason}")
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
