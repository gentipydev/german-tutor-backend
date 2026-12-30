"""The tutor's next call: the time a learner means, what is kept and sent to
the app, the question in the notification, and how the next call opens."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.brain import next_call
from app.brain.desk import CallRequest, DelegationRequest, DeskTiming
from app.brain.next_call import (
    CallQuestion,
    CallTime,
    about_a_call,
    offers_a_call,
    question_of,
    time_of,
)
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain, NextCalls
from app.learners.repository import AgreedCall, happened
from app.learners.schemas import CefrLevel, History, Learner
from app.live.call import CallSpec
from app.live.guard import CallGuard
from app.live.relay import session_start
from app.core.config import get_settings
from app.main import app
from app.sessions.allowance import CallPlan
from app.tutor.persona import greeting_for, instructions_for
from tests.conftest import FakeTextModel, RecordingBrain, bearer, make_token, settings
from tests.test_calls import _call, fake_relay  # noqa: F401
from tests.test_brain_desk import RECORDS, Upstream, delegation, said, settled

BERLIN = ZoneInfo("Europe/Berlin")
# A Tuesday, 15:00 in Berlin.
NOW = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)
MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2, timezone="Europe/Berlin")
FAST = DeskTiming(settle=0.01, classify=0.2, deadline=0.4, busy_after=0.3, repeat_window=2.0,
                  save_grace=0.1)


def wish(**kw) -> CallTime:
    return CallTime(**{k: kw.get(k) for k in CallTime.model_fields})


def local(w: CallTime, now: datetime = NOW, zone: ZoneInfo = BERLIN) -> str:
    at = time_of(w, now, zone)
    return at if isinstance(at, str) else f"{at.astimezone(zone):%a %d %H:%M}"


# ---- The time they mean ------------------------------------------------------

@pytest.mark.parametrize(("said_so", "at"), [
    (wish(in_days=1, hour=6), "Wed 23 18:00"),  # "morgen um sechs"
    (wish(in_days=1, hour=6, half_of_day="am"), "Wed 23 06:00"),
    (wish(in_days=1, hour=9), "Wed 23 09:00"),
    (wish(in_days=1, hour=9, half_of_day="pm"), "Wed 23 21:00"),
    (wish(in_days=1, hour=18, minute=30), "Wed 23 18:30"),
    (wish(in_days=0, hour=8), "Tue 22 20:00"),  # eight this morning is over
    (wish(hour=6), "Tue 22 18:00"),
    (wish(hour=14), "Wed 23 14:00"),  # over today: tomorrow
    (wish(in_minutes=60), "Tue 22 16:00"),
    (wish(weekday="friday", hour=12), "Fri 25 12:00"),
    (wish(weekday="tuesday", hour=18), "Tue 22 18:00"),
    (wish(weekday="tuesday", hour=13), "Tue 29 13:00"),  # today's is over: next week
    (wish(in_days=1, hour=24), "Wed 23 00:00"),
    (wish(in_days=1, hour=12), "Wed 23 12:00"),
])
def test_the_time_they_mean(said_so, at):
    assert local(said_so) == at


@pytest.mark.parametrize(("said_so", "answer"), [
    (None, "time of day is missing"),
    (wish(in_days=1), "time of day is missing"),
    (wish(in_days=1, hour=31), "time of day is missing"),
    (wish(in_days=0, hour=14), "already passed"),
    (wish(in_minutes=1), "already passed"),
    (wish(in_days=40, hour=9), "two weeks"),
    (wish(in_minutes=60 * 24 * 60), "two weeks"),
])
def test_no_call_without_a_time_that_can_be(said_so, answer):
    assert answer in time_of(said_so, NOW, BERLIN)


def test_the_clock_time_stays_when_the_clocks_change():
    saturday = datetime(2026, 3, 28, 14, 0, tzinfo=UTC)  # summer time begins that night
    at = time_of(wish(in_days=1, hour=18), saturday, BERLIN)
    assert at == datetime(2026, 3, 29, 16, 0, tzinfo=UTC)


def test_what_is_about_a_call():
    for text in ("Ruf mich morgen um sechs an!", "Kannst du mich anrufen?", "Call me tomorrow",
                 "Soll ich mich morgen wieder melden, dich anrufen?", "Melde dich morgen"):
        assert about_a_call(text), text
    for text in ("Welche Fehler mache ich?", "Ich rufe.", "Was heißt Meldung?"):
        assert not about_a_call(text), text


# ---- In a conversation ---------------------------------------------------------

def a_brain(model: FakeTextModel, memories: InMemoryMemories | None = None, *,
            learner: Learner = MIA, calls: NextCalls | None = NextCalls(),
            now: datetime = NOW, seconds: int | None = None):
    b = LiveSessionBrain(
        learner=learner, history=History(sessions=1), memory=RECORDS,
        session_id=uuid4(), repo=memories or InMemoryMemories(), model=model,
        settings=settings(brain_enabled=True), timing=FAST, calls=calls, now=lambda: now,
        call=CallSpec(seconds=seconds))
    return b, Upstream()


def ask(b: LiveSessionBrain, up: Upstream, *questions: str) -> None:
    async def go() -> None:
        b.attach(up.send, up.send_app, up.note)
        for i, question in enumerate(questions):
            b.observe(said("tutor", "Das war schön. Soll ich dich wieder anrufen?"))
            b.observe(said("learner", question))
            b.observe(delegation(f"d{i}"))
            await settled(b, 0.6)
        await asyncio.sleep(0.05)
        await b.detach()

    asyncio.run(go())


def request(intent: str, call: CallTime | None = None) -> CallRequest:
    return CallRequest(intent=intent, word=None, call=call)


def test_ruf_mich_morgen_um_sechs_an():
    model = (FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6)))
             .reply(CallQuestion(question_de="Wie war das Kino?",
                                 question_en="How was the cinema?")))
    memories = InMemoryMemories()
    b, up = a_brain(model, memories)
    ask(b, up, "Ich gehe heute ins Kino. Ruf mich morgen um sechs an!")
    at = datetime(2026, 12, 23, 17, 0, tzinfo=UTC)
    [answer] = up.answers()
    assert "tomorrow at 18:00" in answer and "Monday" not in answer
    # The time at once, the question as soon as it is written.
    assert up.app == [
        {"type": "tutor.call", "at": at.isoformat(), "question_de": None, "question_en": None},
        {"type": "tutor.call", "at": at.isoformat(), "question_de": "Wie war das Kino?",
         "question_en": "How was the cinema?"}]
    assert memories.calls[MIA.id] == (at, "Wie war das Kino?")
    writes = model.calls[1]
    assert "tomorrow at 18:00" in writes["instructions"] and "Kino" in writes["input"]


# ---- They hang up on it --------------------------------------------------------

def hang_up_on(b: LiveSessionBrain, up: Upstream, question: str, *, heard: bool,
               after: float = 0.6) -> None:
    """They hang up right after `question`. `heard`: he had passed it on already."""
    async def go() -> None:
        b.attach(up.send, up.send_app, up.note)
        b.observe(said("tutor", "Das war schön mit dir."))
        b.observe(said("learner", question))
        if heard:
            b.observe(delegation("d0"))
            await asyncio.sleep(0)
        await b.detach()
        up.app.append("hung up")
        await asyncio.sleep(after)

    asyncio.run(go())


@pytest.mark.parametrize("heard", [True, False])
def test_a_wish_they_hang_up_on_still_counts(heard):
    model = (FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6)))
             .reply(CallQuestion(question_de="Wie war das Kino?", question_en=None)))
    memories = InMemoryMemories()
    b, up = a_brain(model, memories)
    hang_up_on(b, up, "Ruf mich morgen um sechs an, tschüss!", heard=heard)
    assert memories.calls[MIA.id] == (datetime(2026, 12, 23, 17, 0, tzinfo=UTC),
                                      "Wie war das Kino?")
    # Nothing is sent to anyone who has gone.
    assert up.app == ["hung up"] and up.answers() == []


@pytest.mark.parametrize(("said_last", "calls"), [
    ("Danke, das war schön. Tschüss!", NextCalls()),  # no wish
    ("Ruf mich morgen um sechs an, tschüss!", None)])  # an app that can't set one
def test_any_other_goodbye_starts_nothing(said_last, calls):
    model = FakeTextModel()
    memories = InMemoryMemories()
    b, up = a_brain(model, memories, calls=calls)
    hang_up_on(b, up, said_last, heard=False)
    assert model.calls == [] and memories.calls == {}


def test_after_the_call_is_set_only_its_question_is_still_written():
    """They hang up on his "Dann bis morgen!": nothing is asked twice."""
    question = CallQuestion(question_de="Wie war das Kino?", question_en=None)
    model = FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6))).reply(question)
    memories = InMemoryMemories()
    b, up = a_brain(model, memories)
    parse = model.parse

    async def slow(schema, **kw):
        if schema is CallQuestion:
            await asyncio.sleep(0.2)
        return await parse(schema, **kw)

    model.parse = slow

    async def go() -> None:
        b.attach(up.send, up.send_app, up.note)
        b.observe(said("learner", "Ruf mich morgen um sechs an!"))
        b.observe(delegation("d0"))
        await settled(b, 0.6)
        assert [e["question_de"] for e in up.app] == [None]
        b.observe(said("tutor", "Dann bis morgen um sechs!"))
        b.observe(said("learner", "Tschüss!"))
        await b.detach()
        await asyncio.sleep(0.4)

    asyncio.run(go())
    assert len(model.calls) == 2 and len(up.app) == 1
    assert memories.calls[MIA.id] == (datetime(2026, 12, 23, 17, 0, tzinfo=UTC),
                                      "Wie war das Kino?")


def test_a_wish_that_fails_at_the_end_hurts_nobody():
    memories = InMemoryMemories()
    memories.fail = RuntimeError("away")
    b, up = a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6))),
                    memories)
    hang_up_on(b, up, "Ruf mich morgen um sechs an, tschüss!", heard=True)
    assert memories.calls == {}


def test_agreeing_on_a_call_doesnt_end_this_one():
    """She said "Bis Montag!" with a minute and a half to go (2026-12-26)."""
    b, up = a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=18))))
    ask(b, up, "Ruf mich bitte morgen um 18 Uhr an.")
    assert "unless you have been told that the time is nearly up, ask your next question" in (
        up.answers()[0])
    for _, e in _offers_heard(600):
        assert e["content"].endswith("go on talking: you will be told when the time is up.")
    prompt = instructions_for(MIA, backend=True, calls=True)
    assert "Either way this conversation goes on" in prompt


def test_the_app_asks_what_was_agreed_at_the_end(client, learners):
    sub = uuid4()
    h = bearer(make_token(sub))
    assert client.get("/v1/me/next-call", headers=h).json() == {"call": None}
    at = datetime.now(UTC) + timedelta(hours=20)
    learners.agreed[sub] = AgreedCall(at, "Wie war das Kino?")
    call = client.get("/v1/me/next-call", headers=h).json()["call"]
    assert datetime.fromisoformat(call["at"]) == at
    assert call["question_de"] == "Wie war das Kino?"
    learners.agreed[sub] = AgreedCall(datetime.now(UTC) - timedelta(minutes=1))
    assert client.get("/v1/me/next-call", headers=h).json() == {"call": None}
    assert client.get("/v1/me/next-call").status_code == 401


def test_yes_to_the_offer_never_reads_as_a_question_about_mistakes():
    """"üben" alone means the learner's mistakes; not when they agree on a call."""
    model = FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=18)))
    b, up = a_brain(model)
    ask(b, up, "Ja, morgen um 18 Uhr, dann üben wir weiter.")
    assert "is set for tomorrow at 18:00" in up.answers()[0]


def test_without_a_time_he_asks_and_nothing_is_set():
    b, up = a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1))),
                    memories := InMemoryMemories())
    ask(b, up, "Ruf mich morgen an!")
    assert "time of day is missing" in up.answers()[0]
    assert up.app == [] and memories.calls == {}


def test_a_call_is_cancelled():
    memories = InMemoryMemories()
    memories.calls[MIA.id] = (NOW + timedelta(days=1), None)
    b, up = a_brain(FakeTextModel().reply(request("cancel_call")), memories)
    ask(b, up, "Ruf mich doch nicht an.")
    assert up.answers() == [next_call.CANCELLED]
    assert up.app == [{"type": "tutor.call", "at": None, "question_de": None,
                       "question_en": None}]
    assert memories.calls == {}


@pytest.fixture
def counted(monkeypatch) -> list[str]:
    seen: list[str] = []
    monkeypatch.setattr("app.brain.session.count", lambda learner, event: seen.append(event))
    return seen


def test_an_agreed_call_is_counted_a_cancelled_one_or_none_at_all_isnt(counted):
    ask(*a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=18)))),
        "Ruf mich morgen um 18 Uhr an!")
    assert counted == ["call.agreed"]
    ask(*a_brain(FakeTextModel().reply(request("cancel_call"))), "Ruf mich doch nicht an.")
    ask(*a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1)))),
        "Ruf mich morgen an!")
    assert counted == ["call.agreed"]


@pytest.mark.parametrize(("hours", "kept"), [(0, True), (11, True), (13, False), (None, False)])
def test_the_agreed_call_is_counted_once_as_it_starts(counted, hours, kept):
    b, up = a_brain(FakeTextModel())
    at = None if hours is None else NOW - timedelta(hours=hours)
    b.history = History(sessions=1, call_at=at)
    ask(b, up)
    assert counted == (["call.kept"] if kept else [])


def test_nothing_is_promised_that_isnt_kept():
    memories = InMemoryMemories()
    memories.fail = RuntimeError("away")
    b, up = a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6))),
                    memories)
    ask(b, up, "Ruf mich morgen um sechs an!")
    assert up.answers() == [next_call.NOT_KEPT] and up.app == []


def test_no_model_no_promise():
    b, up = a_brain(FakeTextModel())
    ask(b, up, "Ruf mich morgen um sechs an!")
    assert up.answers() == [next_call.NOT_KEPT] and up.app == []


def test_without_a_time_zone_no_call():
    b, up = a_brain(FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=6))),
                    learner=MIA.model_copy(update={"timezone": None}))
    ask(b, up, "Ruf mich morgen um sechs an!")
    assert up.answers() == [next_call.NO_CLOCK] and up.app == []


def test_he_says_so_when_the_minutes_may_be_gone_by_then():
    monday = datetime(2026, 12, 27, 23, 0, tzinfo=UTC)
    for days, moved in ((1, True), (7, False)):
        model = FakeTextModel().reply(request("plan_call", wish(in_days=days, hour=18)))
        b, up = a_brain(model, calls=NextCalls(minutes_back=monday))
        ask(b, up, "Ruf mich dann an!")
        assert ("the app moves the call to Monday" in up.answers()[0]) is moved


# A Saturday, 21:00 in Berlin; the week's minutes come back on Monday.
SATURDAY = datetime(2026, 12, 26, 20, 0, tzinfo=UTC)
BACK = NextCalls(minutes_back=datetime(2026, 12, 27, 23, 0, tzinfo=UTC))


@pytest.mark.parametrize(("left", "monday"), [(600, False), (185, False), (175, True), (40, True)])
def test_with_the_weeks_minutes_nearly_gone_the_call_is_set_for_monday(left, monday):
    """She agreed on "tomorrow", and the app moved it once the call was over (2026-12-25).
    With three minutes or more left there may be some tomorrow, too."""
    model = FakeTextModel().reply(request("plan_call", wish(in_days=1, hour=17)))
    b, up = a_brain(model, memories := InMemoryMemories(), calls=BACK, now=SATURDAY, seconds=600)
    attach = b.attach

    def later(*args) -> None:
        attach(*args)
        b._began -= 600 - left

    b.attach = later
    ask(b, up, "Ruf mich morgen um fünf an!")
    [answer] = up.answers()
    at = datetime(2026, 12, 28 if monday else 27, 16, 0, tzinfo=UTC)
    assert memories.calls[MIA.id][0] == at
    assert [e["at"] for e in up.app] == [at.isoformat()]
    if monday:
        assert answer.startswith("Tomorrow isn't possible")
        assert "set for Monday, 28 December at 17:00" in answer
        assert "ask whether that suits them" in answer
        assert "tomorrow" not in answer and "may be used up" not in answer
    else:
        assert "set for tomorrow at 17:00" in answer
        assert "the app moves the call to Monday" in answer


def test_from_monday_on_it_stays_as_they_wish():
    model = FakeTextModel().reply(request("plan_call", wish(weekday="tuesday", hour=17)))
    b, up = a_brain(model, memories := InMemoryMemories(), calls=BACK, now=SATURDAY, seconds=100)
    ask(b, up, "Ruf mich am Dienstag um fünf an!")
    assert memories.calls[MIA.id][0] == datetime(2026, 12, 29, 16, 0, tzinfo=UTC)
    assert "isn't possible" not in up.answers()[0]


def test_on_a_sunday_monday_is_tomorrow():
    sunday = SATURDAY - timedelta(hours=5) + timedelta(days=1)
    model = FakeTextModel().reply(request("plan_call", wish(in_days=0, hour=20)))
    b, up = a_brain(model, calls=BACK, now=sunday, seconds=100)
    ask(b, up, "Ruf mich heute Abend um acht an!")
    assert up.answers()[0].startswith("Today isn't possible")
    assert "set for tomorrow, Monday, 28 December at 20:00" in up.answers()[0]


@pytest.mark.parametrize(("wished", "back", "at"), [
    # Over the change of the year.
    ("2027-01-01 09:30", "2027-01-04 00:00", "Mon 2027-01-04 09:30 +0100"),
    # Summer time begins on the wished day, or ends before Monday: the clock time stays.
    ("2026-03-29 18:00", "2026-03-30 00:00", "Mon 2026-03-30 18:00 +0200"),
    ("2026-10-24 18:00", "2026-10-26 00:00", "Mon 2026-10-26 18:00 +0100"),
    # Midnight itself has the new minutes; and a week that begins later in the day (they
    # have been to another time zone): not before them.
    ("2026-12-27 00:00", "2026-12-28 00:00", "Mon 2026-12-28 00:00 +0100"),
    ("2026-12-27 05:00", "2026-12-28 06:00", "Tue 2026-12-29 05:00 +0100"),
])
def test_the_same_time_of_day_once_the_minutes_are_back(wished, back, at):
    """As the app does it (`TutorCalls.fit`)."""
    wished, back = (datetime.fromisoformat(x).replace(tzinfo=BERLIN).astimezone(UTC)
                    for x in (wished, back))
    moved = next_call.once_back(wished, back, BERLIN)
    assert f"{moved.astimezone(BERLIN):%a %Y-%m-%d %H:%M %z}" == at


def test_an_app_that_cant_call_gets_what_it_always_got():
    model = FakeTextModel().reply(DelegationRequest(intent="other", word=None))
    b, up = a_brain(model, calls=None)
    ask(b, up, "Ruf mich morgen um sechs an!")
    assert model.calls[0]["schema"] is DelegationRequest
    assert "plan_call" not in model.calls[0]["instructions"]
    assert up.app == []


# ---- The question ---------------------------------------------------------------

@pytest.mark.parametrize("de", [
    None, "", "Das Kino war gut.", "Wie war dein Termin beim Arzt?",
    "Wie geht es mit den Schulden?", "Hast du das Visum?", "Wie war es in der Kirche?",
    "Wie war das und das und das und das und das und das und das?",
])
def test_what_never_stands_on_a_locked_phone(de):
    assert question_of(CallQuestion(question_de=de, question_en="x")) is None


def test_a_question_keeps_its_english_if_it_has_one():
    assert question_of(CallQuestion(question_de=" Wie war  das Kino? ", question_en=None)) == (
        "Wie war das Kino?", None)


# ---- The prompt, and how the next call opens ----------------------------------------

def test_only_an_app_that_can_call_hears_an_offer():
    without = instructions_for(MIA, backend=True)
    with_calls = instructions_for(MIA, backend=True, calls=True)
    assert "Next call" not in without
    assert with_calls.count("Next call:") == 2 and "offer once to call" in with_calls
    assert "Next call" not in instructions_for(MIA, backend=False, calls=True)
    start = session_start(settings(brain_enabled=True), MIA, calls=True)
    assert "Next call" in start["session"]["instructions"]


def test_he_offers_no_other_call_once_two_were_not_taken():
    usual = instructions_for(MIA, History(), backend=True, calls=True)
    quiet = instructions_for(MIA, History(offer_call=False), backend=True, calls=True)
    assert "offer once to call" in usual and "never offer it yourself" not in usual
    assert "offer once to call" not in quiet and "never offer it yourself" in quiet
    # They can still ask for one, and it is set as ever.
    assert quiet.count("Next call:") == usual.count("Next call:") == 2
    # Without an app that can set one, nothing changes.
    assert instructions_for(MIA, History(offer_call=False), backend=True) == (
        instructions_for(MIA, History(), backend=True))


def test_the_agreed_call_opens_with_its_question():
    h = History(sessions=2, call_at=NOW, call_question="Wie war das Kino?",
                last_notes="Mia talked about films.")
    for later in (timedelta(minutes=-20), timedelta(0), timedelta(days=5)):
        text = greeting_for(MIA, h, now=NOW + later)
        assert "agreed on last time" in text and "Wie war das Kino?" in text
    for later in (timedelta(hours=-5), timedelta(days=9)):
        assert "Willkommen zurück" in greeting_for(MIA, h, now=NOW + later)


def test_an_agreed_call_happens_once():
    agreed_in = NOW - timedelta(days=1)
    assert not happened(NOW, agreed_in, agreed_in)
    assert not happened(NOW, agreed_in, NOW - timedelta(hours=3))  # another one before it
    assert happened(NOW, agreed_in, NOW - timedelta(minutes=10))
    assert happened(NOW, agreed_in, NOW + timedelta(days=1))
    # Agreed for in twenty minutes: the conversation it was agreed in isn't it.
    assert not happened(NOW, NOW - timedelta(minutes=20), NOW - timedelta(minutes=20))


# ---- The route and the guard ---------------------------------------------------------

@pytest.mark.parametrize(("query", "can"), [
    ("?can_call=1", True), ("", False), ("?can_call=1&topic=baecker&mode=mission", False)])
def test_the_route_asks_the_app(client, fake_relay, query, can):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: settings(brain_enabled=True)
    _call(client, query)
    instructions = fake_relay["start"]["session"]["instructions"]
    assert ("Next call:" in instructions) is can
    calls = RecordingBrain.instances[-1].built_with.get("calls")
    assert (calls is not None) is can
    if can:  # a free call can use up the week's ten minutes
        assert calls.minutes_back is not None


@pytest.mark.parametrize("offer", [True, False])
def test_he_is_reminded_to_offer_one_only_if_he_may(client, learners, fake_relay,  # noqa: F811
                                                    monkeypatch, offer):
    async def history(_):
        return History(offer_call=offer)

    monkeypatch.setattr(learners, "history", history)
    app.dependency_overrides[get_settings] = lambda: settings(brain_enabled=True)
    _call(client, "?can_call=1")
    assert fake_relay["guard"]._offer_call is offer
    told = fake_relay["start"]["session"]["instructions"]
    assert ("never offer it yourself" in told) is not offer


def _offers_heard(limit: int, mode: str = "free", offer: bool = True, says: dict | None = None,
                  ends_by: str = "limit") -> list[tuple[int, dict]]:
    """The notes about the next call, with the seconds left. `says`: his words, by
    the seconds left."""
    clock = [0.0]
    guard = CallGuard(CallPlan(mode=mode, limit_seconds=limit, ends_by=ends_by, closing=20),
                      clock=lambda: clock[0], tick=0.001, tail=0.0, offer_call=offer)
    sent = []

    async def send(event):
        sent.append((round(limit - clock[0]), event))
        return "nb_1"

    async def to_app(event):
        pass

    async def go():
        run = asyncio.create_task(guard.run(send, to_app))
        for left in (*(x for x in (150, 125, 119, 100, 80, 69, 40, 34) if x < limit), -1):
            clock[0] = limit - left
            if left in (says or {}):
                guard.observe(json.dumps({"type": "session.output_transcript.delta",
                                          "delta": says[left]}))
            await asyncio.sleep(0.01)
        clock[0] += 60
        await run

    asyncio.run(go())
    return [(left, e) for left, e in sent if "offered your next call" in e["content"]]


@pytest.mark.parametrize(("limit", "mode", "offer", "told"), [
    (240, "free", True, [119, 69]), (240, "free", False, []), (240, "mission", True, []),
    (200, "free", True, [])])
def test_near_the_end_he_hears_that_he_may_offer(limit, mode, offer, told):
    """Two minutes before the end, and once more if he still hasn't: in time to agree
    on a day and an hour before he says goodbye."""
    heard = _offers_heard(limit, mode, offer)
    assert [left for left, _ in heard] == told
    assert all(e["type"] == "session.thinking.append" for _, e in heard)


def test_who_has_offered_hears_nothing_of_it_again():
    assert [left for left, _ in _offers_heard(600, says={150: "Soll ich dich anrufen? "})] == []
    assert [left for left, _ in _offers_heard(600, says={
        100: "Wollen wir am Montag wieder sprechen? "})] == [119]
    assert [left for left, _ in _offers_heard(600, says={100: "Was machst du? "})] == [119, 69]


def test_once_the_weeks_minutes_are_used_up_he_offers_a_day_from_monday_on():
    [(_, first), (_, second)] = _offers_heard(600, ends_by="allowance")
    assert "About two minutes are left" in first["content"]
    assert "About a minute is left" in second["content"]
    for text in (first["content"], second["content"]):
        # Monday first: at the end of the note it wasn't followed (2026-12-25).
        assert text.index("new ones come on Monday") < text.index("offer to call them again")
        assert "on Monday or later, and ask only for the time" in text
        assert "which day and time" not in text
        # (Said as it stands there, the guard and the call log know it for the offer.)
        assert offers_a_call(text[text.index('"Ab Montag'):])
    for _, e in _offers_heard(600):
        assert "Monday" not in e["content"] and "which day and time" in e["content"]
