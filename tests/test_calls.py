"""Live calls with a purpose and a limit (the course, phase 3): the daily
allowance, each call's limit, the idle guard, a unit's Sprechzeit (its
instructions and its result), and the calm way a call ends or is refused.
Against stand-ins only: no model is ever called."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import websockets
from sqlalchemy.dialects import postgresql

from app.api.routes import live as live_route
from app.brain.analyzer import Analysis, Mistake
from app.brain.coach import IN_ROLE, CoachState, next_whisper
from app.brain.memory import UNLOADED, Today
from app.learners.schemas import (
    Address,
    CefrLevel,
    ExplanationAmount,
    Learner,
    Preferences,
)
from app.live.guard import ASK_IDLE, CLOSE_FREE, CLOSE_MISSION, CallGuard
from app.live.mission import result_of, uses, phrase_words
from app.live.relay import SPEAK_FIRST, relay, session_start
from app.sessions.allowance import (
    CallPlan,
    CallRecord,
    InMemoryCallLog,
    LoggedCall,
    allowance_for,
    allowance_of,
    call_statement,
    day_of,
    plan_call,
    used_statement,
)
from app.topics.content import topics as authored
from app.tutor.persona import instructions_for, mission_greeting
from app.tutor.registry import EMMA, NICO
from tests.conftest import MemoryRecorder, bearer, make_token, settings
from tests.prepared_topic import PREPARED
from tests.test_brain_coach import EX
from tests.test_live_delegation import START, STARTED, App, Live

NOW = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)
BAECKER = next(t for t in authored() if t.id == "baecker")
HALLO = next(t for t in authored() if t.course is not None and t.level == CefrLevel.A0)


def learner(level=CefrLevel.A1, **kw) -> Learner:
    return Learner(id=uuid4(), display_name="Mia", level=level, **kw)


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


# ---- The day and its allowance ---------------------------------------------------

def test_the_day_is_the_learners_own_and_utc_without_a_timezone():
    berlin = learner(timezone="Europe/Berlin")
    start, end = day_of(berlin, datetime(2026, 12, 17, 23, 30, tzinfo=UTC))
    # 23:30 UTC is already the 18th in Berlin.
    assert start == datetime(2026, 12, 17, 23, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 18, 23, 0, tzinfo=UTC)
    start, _ = day_of(learner(), NOW)
    assert start == datetime(2026, 12, 17, tzinfo=UTC)


def test_what_a_call_used_counts_billed_seconds_then_the_wall_clock():
    who = uuid4()
    log = InMemoryCallLog(calls=[
        LoggedCall(who, NOW - timedelta(hours=3), NOW - timedelta(hours=2, minutes=55), 312.0),
        # ended, never billed: its wall clock (60 s)
        LoggedCall(who, NOW - timedelta(hours=2), NOW - timedelta(hours=2) + timedelta(seconds=60)),
        # running now: what is billed, or the wall clock if that is more (40 s)
        LoggedCall(who, NOW - timedelta(seconds=40), None, 30.0),
        # cut off long ago without a count: a minute
        LoggedCall(who, NOW - timedelta(hours=1), None, None),
        # yesterday, and someone else's: not counted
        LoggedCall(who, NOW - timedelta(days=1), NOW - timedelta(days=1) + timedelta(minutes=5), 300.0),
        LoggedCall(uuid4(), NOW - timedelta(minutes=5), NOW, 300.0),
    ])
    since, _ = day_of(learner(), NOW)
    assert asyncio.run(log.used_seconds(who, since, NOW)) == 312 + 60 + 40 + 60


def test_the_used_seconds_read_names_the_learner_and_the_day():
    who = uuid4()
    text = sql(used_statement(who, NOW, NOW, 900))
    where = text.split("WHERE", 1)[1]
    assert "tutor_sessions.learner_id = %(learner_id_1)s::UUID" in where
    assert "tutor_sessions.started_at >= " in where
    assert "billed_seconds" in text and "INSERT" not in text and "UPDATE" not in text
    one = sql(call_statement(who, uuid4()))
    assert "tutor_sessions.learner_id = %(learner_id_1)s::UUID" in one.split("WHERE", 1)[1]


def test_the_allowance_says_what_is_left_and_how_long_calls_last():
    s = settings()
    a = allowance_of(s, learner(CefrLevel.A0), 250.4, NOW)
    assert a.limited and a.daily_seconds == 600 and a.used_seconds == 250
    assert a.left_seconds == 350 and a.mission_seconds == 180 and a.free_seconds == 900
    assert a.resets_at == datetime(2026, 12, 18, tzinfo=UTC) and a.can_start
    assert allowance_of(s, learner(CefrLevel.A2), 0, NOW).mission_seconds == 300
    assert allowance_of(s, learner(CefrLevel.A1), 700, NOW).left_seconds == 0
    # Every level has the 10 minutes (2026-12-18); a narrower setting frees
    # the levels it leaves out.
    b1 = allowance_of(s, learner(CefrLevel.B1), 9999, NOW)
    assert b1.limited and not b1.can_start and b1.left_seconds == 0
    beginners = settings(call_limit_levels="A0,A1,A2")
    free_b1 = allowance_of(beginners, learner(CefrLevel.B1), 9999, NOW)
    assert not free_b1.limited and free_b1.can_start


def test_a_level_outside_the_setting_never_reads_the_log():
    log = InMemoryCallLog(fail=RuntimeError("never read"))
    a = asyncio.run(allowance_for(settings(call_limit_levels="A0,A1,A2"), log,
                                  learner(CefrLevel.B2), lambda: NOW))
    assert not a.limited and a.used_seconds == 0


def test_a_calls_limit_is_the_smaller_of_its_own_and_whats_left():
    s = settings()
    a1 = learner(CefrLevel.A1)
    full = allowance_of(s, a1, 0, NOW)
    assert plan_call(s, a1, "mission", full) == CallPlan(
        mode="mission", limit_seconds=240, ends_by="limit", idle_ask=30, idle_end=75,
        closing=20)
    assert plan_call(s, a1, "free", full).limit_seconds == 600  # the day's 600 < 900
    assert plan_call(s, a1, "free", full).ends_by == "allowance"
    late = allowance_of(s, a1, 500, NOW)  # 100 s left
    assert (plan_call(s, a1, "mission", late).limit_seconds, plan_call(
        s, a1, "mission", late).ends_by) == (100, "allowance")
    assert plan_call(s, a1, "mission", allowance_of(s, a1, 560, NOW)) is None  # 40 < 45
    b1 = learner(CefrLevel.B1)
    assert plan_call(s, b1, "free", allowance_of(s, b1, 0, NOW)) == CallPlan(
        mode="free", limit_seconds=600, ends_by="allowance", idle_ask=30, idle_end=75,
        closing=20)
    beginners = settings(call_limit_levels="A0,A1,A2")
    assert plan_call(beginners, b1, "free",
                     allowance_of(beginners, b1, 0, NOW)) == CallPlan(mode="free")


def test_the_settings_read_their_lists():
    s = settings(mission_seconds="A0=120, a1=200", daily_live_seconds=900)
    assert s.mission_seconds_for(CefrLevel.A0) == 120
    assert s.mission_seconds_for(CefrLevel.A1) == 200
    assert s.mission_seconds_for(CefrLevel.A2) == 300  # not named: the other
    with pytest.raises(ValueError):
        settings(mission_seconds="A0=5")


# ---- The routes ---------------------------------------------------------------------

def test_the_allowance_comes_with_the_bootstrap_and_on_its_own(client, learners, calls):
    sub = uuid4()
    h = bearer(make_token(sub))
    client.get("/v1/me", headers=h)  # created at A1
    calls.calls.append(LoggedCall(sub, datetime.now(UTC) - timedelta(minutes=10),
                                  datetime.now(UTC) - timedelta(minutes=6), 240.0))
    a = client.get("/v1/me/allowance", headers=h).json()
    assert a["limited"] and a["used_seconds"] == 240 and a["left_seconds"] == 360
    assert client.get("/v1/bootstrap", headers=h).json()["allowance"] == a
    assert client.get("/v1/me/allowance").status_code == 401


def test_a_bootstrap_without_its_allowance_still_answers(client, calls):
    calls.fail = RuntimeError("database away")
    r = client.get("/v1/bootstrap", headers=bearer())
    assert r.status_code == 200 and r.json()["allowance"] is None


def test_a_call_is_read_by_its_learner_alone(client, calls):
    sub, other = uuid4(), uuid4()
    sid = uuid4()
    calls.records[sid] = (sub, CallRecord(
        id=sid, topic_id="baecker", mode="mission", started_at=NOW, ended_at=NOW,
        end_reason="limit", limit_seconds=240,
        mission={"used": ["Ich hätte gern …"], "turns": 4, "seconds": 240, "done": True},
        recap_de=None, recap_en=None))
    r = client.get(f"/v1/me/calls/{sid}", headers=bearer(make_token(sub)))
    assert r.status_code == 200 and r.json()["mission"]["done"] is True
    assert client.get(f"/v1/me/calls/{sid}",
                      headers=bearer(make_token(other))).status_code == 404
    assert client.get(f"/v1/me/calls/{uuid4()}",
                      headers=bearer(make_token(sub))).status_code == 404


# ---- The live route -------------------------------------------------------------------

@pytest.fixture
def fake_relay(monkeypatch):
    seen: dict = {}

    async def relay(websocket, settings, start, on_event, brain=None, guard=None):
        seen.update(start=start, guard=guard, brain=brain)
        if (feed := seen.get("feed")) is not None:
            feed(guard)
        await websocket.send_text('{"type": "session.started"}')
        return seen.get("ends", "client")

    monkeypatch.setattr(live_route, "relay", relay)
    return seen


def _call(client, query: str, sub=None) -> list[dict]:
    MemoryRecorder.instances.clear()
    got = []
    with client.websocket_connect(f"/v1/live{query}",
                                  headers=bearer(make_token(sub or uuid4()))) as ws:
        while True:
            try:
                got.append(ws.receive_json())
            except Exception:
                break
            if got[-1]["type"] in ("session.started", "call.refused"):
                break
    return got


def test_a_sprechzeit_tells_the_app_its_limits_first(client, fake_relay):
    got = _call(client, "?topic=baecker&mode=mission&tutor=emma")
    limits = got[0]
    assert limits["type"] == "call.limits" and limits["mode"] == "mission"
    assert limits["topic"] == "baecker" and limits["limit_seconds"] == 240
    assert limits["ends_by"] == "limit" and limits["allowance"]["left_seconds"] == 600
    rec = MemoryRecorder.instances[0]
    assert (rec.call.topic_id, rec.call.mode, rec.call.limit_seconds) == (
        "baecker", "mission", 240)
    instructions = fake_relay["start"]["session"]["instructions"]
    assert "Sprechzeit" in instructions and "ich bin die Verkäuferin" in instructions
    first = fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    assert first.startswith(SPEAK_FIRST + "Say hello to") and "ich bin die Verkäuferin" in first
    assert fake_relay["guard"].plan.limit_seconds == 240


def test_a_mission_needs_a_unit_of_the_course(client, fake_relay, topics):
    topics.authored.append(PREPARED)
    got = _call(client, "?topic=probe_debate&mode=mission")  # B1's: no mission
    assert got[0]["mode"] == "free"
    assert "Sprechzeit" not in fake_relay["start"]["session"]["instructions"]
    assert '"Homeoffice oder Büro?"' in fake_relay["start"]["session"]["instructions"]


def test_every_level_has_the_ten_minutes(client, learners, fake_relay):
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, level=CefrLevel.C1)
    got = _call(client, "", sub)
    assert got[0]["type"] == "call.limits" and got[0]["mode"] == "free"
    assert got[0]["limit_seconds"] == 600 and got[0]["ends_by"] == "allowance"
    assert fake_relay["guard"] is not None


def test_a_level_outside_the_setting_calls_as_before(client, learners, fake_relay):
    from app.core.config import get_settings
    from app.main import app

    app.dependency_overrides[get_settings] = lambda: settings(
        live_voices="cedar,marin", call_limit_levels="A0,A1,A2")
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, level=CefrLevel.B1)
    got = _call(client, "", sub)
    assert [e["type"] for e in got] == ["session.started"]  # no limits told
    assert fake_relay["guard"] is None
    assert MemoryRecorder.instances[0].call.limit_seconds is None


def test_with_the_day_used_up_a_call_is_refused_calmly(client, calls, fake_relay):
    sub = uuid4()
    calls.calls.append(LoggedCall(sub, datetime.now(UTC) - timedelta(minutes=20),
                                  datetime.now(UTC) - timedelta(minutes=9), 590.0))
    got = _call(client, "?topic=baecker&mode=mission", sub)
    assert got[0]["type"] == "call.refused" and got[0]["reason"] == "allowance"
    assert got[0]["allowance"]["left_seconds"] == 10
    assert MemoryRecorder.instances == [] and "start" not in fake_relay  # nothing ran


def test_an_unreadable_day_never_stops_a_call(client, calls, fake_relay):
    calls.fail = RuntimeError("database away")
    got = _call(client, "?topic=baecker&mode=mission")
    assert got[0]["type"] == "call.limits" and got[0]["limit_seconds"] == 240


def test_a_sprechzeit_keeps_its_result_and_marks_its_station(client, topics, fake_relay):
    sub = uuid4()

    def feed(guard: CallGuard) -> None:
        for text in ("Guten Morgen! Ich hätte gerne vier Brötchen.", "Ja, eine Brezel.",
                     "Kann ich mit Karte bezahlen?"):
            guard.observe(json.dumps({"type": "session.input_transcript.delta",
                                      "delta": text}))
            guard.observe(json.dumps({"type": "session.output_transcript.delta",
                                      "delta": "Gern."}))
        guard.started -= 130  # as if it ran 130 s
    fake_relay.update(feed=feed, ends="limit")
    _call(client, "?topic=baecker&mode=mission", sub)
    rec = MemoryRecorder.instances[0]
    assert rec.finished == "limit"
    assert rec.result == {"used": ["Ich hätte gern …", "Kann ich mit Karte bezahlen?"],
                          "turns": 3, "seconds": 130, "done": True}
    assert (sub, "baecker", "sprechzeit") in topics.station_rows


def test_a_short_sprechzeit_is_kept_but_not_marked_done(client, topics, fake_relay):
    sub = uuid4()

    def feed(guard: CallGuard) -> None:
        guard.observe(json.dumps({"type": "session.input_transcript.delta",
                                  "delta": "Hallo"}))
    fake_relay.update(feed=feed)
    _call(client, "?topic=baecker&mode=mission", sub)
    assert MemoryRecorder.instances[0].result["done"] is False
    assert (sub, "baecker", "sprechzeit") not in topics.station_rows


# ---- The relay's third task, against a stand-in for GPT-Live -------------------------

def _relay(live: Live, app: App, guard: CallGuard) -> str:
    async def main() -> str:
        async with websockets.serve(live, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            s = settings(live_endpoint=f"ws://127.0.0.1:{port}/live", live_debug_log="")
            return await asyncio.wait_for(relay(app, s, START, guard=guard), 10)
    return asyncio.run(main())


def _quick(plan: CallPlan) -> CallGuard:
    return CallGuard(plan, tick=0.02, quiet=0.15, grace=0.5, tail=0.05)


def test_a_call_ends_calmly_at_its_limit():
    guard = _quick(CallPlan(mode="mission", limit_seconds=1, ends_by="limit",
                            closing=0.5))
    app = App(patience=5)
    live = Live([STARTED])
    assert _relay(live, app, guard) == "limit"
    told = [e["content"] for e in live.sent("session.instructions.append")]
    assert told == [CLOSE_MISSION]
    assert live.sent("session.instructions.append")[0]["event_id"].startswith("nb_")
    assert app.got[-1] == {"type": "call.end", "reason": "limit"}
    assert "error" not in app.kinds()


def test_a_call_that_uses_up_the_day_ends_with_that_reason():
    guard = _quick(CallPlan(mode="free", limit_seconds=1, ends_by="allowance",
                            closing=0.4))
    live = Live([STARTED])
    app = App(patience=5)
    assert _relay(live, app, guard) == "allowance"
    assert [e["content"] for e in live.sent("session.instructions.append")] == [CLOSE_FREE]
    assert app.got[-1] == {"type": "call.end", "reason": "allowance"}


def test_the_tutor_finishes_his_sentence_before_the_end():
    guard = _quick(CallPlan(mode="free", limit_seconds=1, ends_by="limit", closing=0))
    talk = [{"type": "session.output_transcript.delta", "delta": "Tschüss! "}]

    class Talking(Live):
        async def __call__(self, ws) -> None:
            self.got.append(json.loads(await ws.recv()))
            for _ in range(60):  # 1.2 s of words, past the limit
                await ws.send(json.dumps(talk[0]))
                await asyncio.sleep(0.02)
            async for raw in ws:
                self.got.append(json.loads(raw))

    app = App(patience=5)
    assert _relay(Talking([]), app, guard) == "limit"
    assert guard.elapsed >= 1.2  # waited for him to finish


def test_a_silent_learner_is_asked_once_then_the_call_ends():
    guard = _quick(CallPlan(mode="mission", idle_ask=0.3, idle_end=0.8))
    live = Live([STARTED])
    app = App(patience=5)
    assert _relay(live, app, guard) == "idle"
    assert [e["content"] for e in live.sent("session.instructions.append")] == [ASK_IDLE]
    assert app.got[-1] == {"type": "call.end", "reason": "idle"}


def test_the_learners_words_start_the_idle_count_again():
    guard = _quick(CallPlan(mode="mission", limit_seconds=2, ends_by="limit",
                            closing=0, idle_ask=None, idle_end=0.6))

    class Chatty(Live):
        async def __call__(self, ws) -> None:
            self.got.append(json.loads(await ws.recv()))
            for _ in range(8):  # a word every 0.3 s for 2.4 s
                await ws.send(json.dumps({"type": "session.input_transcript.delta",
                                          "delta": "ja "}))
                await asyncio.sleep(0.3)
            async for raw in ws:
                self.got.append(json.loads(raw))

    assert _relay(Chatty([]), App(patience=5), guard) == "limit"  # never idle


# ---- Time to think (the audit of 2026-12-22, item 6) -----------------------------------

def _on_its_own_clock(monkeypatch, says, plan=None):
    """The guard alone, with the seconds it really uses, on a clock that jumps:
    `says(t)` gives the words of that quarter of a second, as (who, word). Returns
    why and when the call ended, and when the tutor was told what."""
    now = 0.0
    told: list[tuple[float, str]] = []
    guard = CallGuard(plan or CallPlan(mode="free", limit_seconds=600, ends_by="limit",
                                       closing=20, idle_ask=30, idle_end=75),
                      clock=lambda: now)

    async def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds
        for who, word in says(now, told):
            kind = "input" if who == "learner" else "output"
            guard.observe(json.dumps({"type": f"session.{kind}_transcript.delta", "delta": word}))

    async def send_event(event: dict) -> str:
        told.append((now, event["content"]))
        return "nb_1"

    ended_at = 0.0

    async def send_app(event: dict) -> None:
        nonlocal ended_at
        ended_at = now

    monkeypatch.setattr("app.live.guard.asyncio.sleep", sleep)
    reason = asyncio.run(guard.run(send_event, send_app))
    return reason, ended_at, told


def test_the_tutors_own_talking_does_not_use_up_their_time_to_think(monkeypatch):
    """The learner asks something, the tutor explains for 20 seconds: the 30
    seconds to think begin when the tutor has finished, and so do the 75."""
    def says(t, told):
        if t <= 1:
            yield "learner", "Warum? "
        elif 2 <= t <= 22:
            yield "tutor", "weil "

    reason, ended_at, told = _on_its_own_clock(monkeypatch, says)
    assert [text for _, text in told] == [ASK_IDLE]
    assert told[0][0] == pytest.approx(22 + 30, abs=0.5)
    assert reason == "idle" and ended_at == pytest.approx(22 + 75, abs=0.5)


def test_the_question_waits_for_the_tutor_in_a_call_without_an_idle_end(monkeypatch):
    def says(t, told):
        if 2 <= t <= 22:
            yield "tutor", "weil "

    plan = CallPlan(mode="free", limit_seconds=60, ends_by="limit", closing=0, idle_ask=30)
    reason, _, told = _on_its_own_clock(monkeypatch, says, plan)
    assert reason == "limit"
    assert [round(at) for at, text in told if text == ASK_IDLE] == [52]


def test_the_question_after_a_long_silence_offers_help():
    """The tutor doesn't step into their silence by himself any more
    (persona.py), so this question is also for a learner who is stuck."""
    assert "whether they are still there" in ASK_IDLE and "would like help" in ASK_IDLE


def test_asking_whether_they_are_there_does_not_keep_the_call_open(monkeypatch):
    """The tutor's "Bist du noch da?" is no turn of theirs to wait after."""
    def says(t, told):
        if t <= 1:
            yield "learner", "Hallo. "
        elif told and told[0][0] + 1 <= t <= told[0][0] + 4:
            yield "tutor", "Bist du noch da? "

    reason, ended_at, told = _on_its_own_clock(monkeypatch, says)
    assert [text for _, text in told] == [ASK_IDLE]
    assert reason == "idle" and ended_at == pytest.approx(1 + 75, abs=0.5)


def test_a_learner_who_answers_gets_the_whole_time_again(monkeypatch):
    def says(t, told):
        if t <= 1:
            yield "learner", "Hallo. "
        elif told and told[0][0] + 1 <= t <= told[0][0] + 3:
            yield "tutor", "Bist du noch da? "
        elif 40 <= t <= 41:
            yield "learner", "Ja, Moment. "
        elif 42 <= t <= 50:
            yield "tutor", "Kein Problem. "

    reason, ended_at, told = _on_its_own_clock(monkeypatch, says)
    assert [round(at) for at, _ in told] == [31, 80]
    assert reason == "idle" and ended_at == pytest.approx(50 + 75, abs=0.5)


def test_a_tutor_talking_to_nobody_does_not_keep_the_call_open(monkeypatch):
    """Whatever he goes on saying, two and a half minutes after the learner's
    last word the call ends."""
    def says(t, told):
        if t <= 1:
            yield "learner", "Hallo. "
        elif t % 10 < 3:
            yield "tutor", "Nimm dir Zeit. "

    reason, ended_at, told = _on_its_own_clock(monkeypatch, says)
    assert [text for _, text in told] == [ASK_IDLE]
    assert reason == "idle" and ended_at <= 1 + 2 * 75 + 7


def test_the_learner_hanging_up_ends_it_as_before():
    guard = _quick(CallPlan(mode="mission", limit_seconds=30, ends_by="limit",
                            closing=20))
    app = App(says=[], patience=0.3)
    assert _relay(Live([STARTED]), app, guard) == "client"
    assert "call.end" not in app.kinds()


# ---- A mission's result --------------------------------------------------------------

def test_a_phrase_counts_with_its_words_in_order_and_small_differences():
    said = phrase_words("Guten Morgen! Ich hätte gerne vier Brötchen, bitte.")
    assert uses("Ich hätte gern …", said)
    assert uses("Guten Morgen!", said)
    assert not uses("Kann ich mit Karte bezahlen?", said)
    assert uses("Danke, Ihnen auch!", phrase_words("danke ihnen auch"))
    assert not uses("Danke, Ihnen auch!", phrase_words("Danke. Und ich gehe jetzt nach Hause auch"))
    assert uses("Ich heiße …", phrase_words("Ich HEISSE Mia"))


def test_a_sprechzeit_is_done_after_a_minute_with_three_turns():
    m = BAECKER.course.mission
    assert result_of(m, ["Ja", "Nein", "Danke"], 61)["done"]
    assert not result_of(m, ["Ja", "Nein"], 200)["done"]
    assert not result_of(m, ["Ja", "Nein", "Danke"], 59)["done"]
    assert result_of(m, [], 0) == {"used": [], "turns": 0, "seconds": 0, "done": False}


# ---- The mission's instructions -------------------------------------------------------

def _block(text: str) -> str:
    return text[text.index("Today's speaking task"):]


@pytest.mark.parametrize("level", [CefrLevel.A0, CefrLevel.A1, CefrLevel.A2])
@pytest.mark.parametrize("tutor", [NICO, EMMA])
def test_the_mission_block_for_each_level_and_tutor(level, tutor):
    unit = next(t for t in authored() if t.course is not None and t.level == level)
    m = unit.course.mission
    text = instructions_for(learner(level), topic=unit, mission=True, tutor=tutor)
    block = _block(text)
    own = m.opening.f if tutor is EMMA else m.opening.m
    other = m.opening.m if tutor is EMMA else m.opening.f
    assert f'"{own}"' in block and (own == other or other not in block)
    assert all(f'"{p.de}"' in block for p in m.phrases)
    assert "two answers to choose from" in block and "No grammar lectures" in block
    assert "time is nearly up" in block
    assert ("single words" in block) == (level == CefrLevel.A0)
    # The topic's one line of "Diskutier es live" is not there: the block is.
    assert "start a short role play on it" not in text
    assert text.startswith(f"You are {tutor.name},")


@pytest.mark.parametrize("amount,expected", [
    (ExplanationAmount.OFTEN, "you may add a few words in English"),
    (ExplanationAmount.WHEN_STUCK, "use English only when they are stuck"),
    (ExplanationAmount.GERMAN_ONLY, "Speak only German, even when they are stuck"),
])
def test_the_mission_keeps_to_the_learners_explanation_setting(amount, expected):
    mia = learner(CefrLevel.A2, preferences=Preferences(explanation_amount=amount))
    assert expected in _block(instructions_for(mia, topic=BAECKER, mission=True))


def test_sie_learners_get_the_scene_with_sie():
    mia = learner(preferences=Preferences(address=Address.SIE))
    assert 'with "Sie" instead of "du"' in _block(
        instructions_for(mia, topic=BAECKER, mission=True))
    assert '(with "Sie" instead of "du")' in mission_greeting(mia, BAECKER)


def test_without_mission_a_unit_is_the_one_line_of_before():
    plain = instructions_for(learner(), topic=BAECKER)
    assert "Sprechzeit" not in plain and "start a short role play on it" in plain


def test_the_greeting_sets_the_scene_and_starts_with_the_first_line():
    text = mission_greeting(learner(), BAECKER, EMMA)
    assert '"Wir spielen: Du bist in der Bäckerei, ich bin die Verkäuferin."' in text
    assert '"Guten Morgen! Was darf es sein?"' in text and "Mia" in text
    start = session_start(settings(), learner(), topic=BAECKER, mission=True, tutor=NICO)
    assert "ich bin der Verkäufer" in start["session"]["input"][0]["content"][0]["text"]


def test_a_partner_with_a_name_is_the_tutor_under_their_own():
    """„Ich heiße Lena“ would be odd from Nico, and confusing from Emma."""
    hallo = next(t for t in authored() if t.id == "hallo")
    assert hallo.partner_name == "Lena"
    assert '"Hallo! Ich heiße Nico. Und du?"' in mission_greeting(learner(), hallo, NICO)
    assert '"Hallo! Ich heiße Emma. Und du?"' in mission_greeting(learner(), hallo, EMMA)
    assert BAECKER.partner_name is None


def test_whispers_in_a_sprechzeit_keep_to_the_role():
    mia = learner(CefrLevel.A2)
    slip = Mistake(key="case.accusative", said="ich hätte gern ein Kuchen",
                   correct="ich hätte gern einen Kuchen", detail=None, confidence=0.95,
                   blocks_meaning=False, tutor_corrected=False)
    a = Analysis(EX, [slip], level="at")
    today = Today()
    today.slips["case.accusative"] = 2
    w = next_whisper(a, learner=mia, memory=UNLOADED, today=today, state=CoachState(),
                     now=100, mission=True)
    assert w is not None and w.text.endswith(IN_ROLE)
    plain = next_whisper(a, learner=mia, memory=UNLOADED, today=today, state=CoachState(),
                         now=100)
    assert plain.text.endswith("recast it gently, once.")
