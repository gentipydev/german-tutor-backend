"""The learner's course state (app/course_state/, routes in
app/api/routes/course_state.py, the course's phase 4): review cards and
grammar marks (the latest edit wins), days of practice (each count only
grows), the notebook's words and patterns to review; one learner's alone;
the SQL names the learner and keeps the rules."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.dialects import postgresql

from app.course_state.repository import (
    cards_statement,
    days_statement,
    review_words_statement,
    rule_cards_statement,
    store_cards_statement,
    store_days_statement,
)
from app.course_state.schemas import CardIn, DayIn, ReviewWord
from app.learners.schemas import CefrLevel, Learner
from tests.conftest import bearer, make_token

NOW = datetime.now(UTC)
DAY = timedelta(days=1)


def learner(learners, level: str = "A1") -> tuple[UUID, dict[str, str]]:
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level=CefrLevel(level))
    return sub, bearer(make_token(sub))


def card(key: str, at: datetime, **state) -> dict:
    return {"key": key, "state": state or {"due": "2026-12-20T08:00:00Z"},
            "edited_at": at.isoformat()}


def test_a_new_learner_has_nothing_yet(client, learners):
    _, h = learner(learners)
    r = client.get("/v1/me/course", headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"cards": [], "days": [], "words": [], "patterns": []}
    assert "etag" in r.headers


def test_cards_come_back_as_sent_and_the_latest_edit_wins(client, learners):
    _, h = learner(learners)
    r = client.post("/v1/me/course/cards", headers=h, json={"cards": [
        card("word:baecker/brot", NOW - 2 * DAY, stability=3.1),
        card("g:case.accusative", NOW - DAY, done="2026-12-16", right=3, total=4)]})
    assert r.status_code == 200, r.text and r.json() == {"stored": 2}
    # An older edit (another phone's, sent late) changes nothing.
    r = client.post("/v1/me/course/cards", headers=h, json={"cards": [
        card("word:baecker/brot", NOW - 3 * DAY, stability=1.0)]})
    assert r.json() == {"stored": 0}
    # A later one wins; the same request again changes nothing more.
    later = {"cards": [card("word:baecker/brot", NOW - DAY / 2, stability=9.9)]}
    assert client.post("/v1/me/course/cards", headers=h, json=later).json() == {"stored": 1}
    assert client.post("/v1/me/course/cards", headers=h, json=later).json() == {"stored": 0}
    cards = {c["key"]: c for c in client.get("/v1/me/course", headers=h).json()["cards"]}
    assert cards["word:baecker/brot"]["state"] == {"stability": 9.9}
    assert cards["g:case.accusative"]["state"]["right"] == 3


def test_an_edit_from_the_future_counts_as_now(client, learners, course_state):
    who, h = learner(learners)
    client.post("/v1/me/course/cards", headers=h,
                json={"cards": [card("word:cafe/tee", NOW + 30 * DAY)]})
    kept = course_state.kept_cards[(who, "word:cafe/tee")]
    assert kept.edited_at <= datetime.now(UTC)
    # So an honest edit an hour later still wins.
    r = client.post("/v1/me/course/cards", headers=h, json={"cards": [
        card("word:cafe/tee", datetime.now(UTC) + timedelta(seconds=1), stability=2.0)]})
    assert r.json() == {"stored": 1}


def test_a_card_must_be_named_and_small(client, learners):
    _, h = learner(learners)
    for bad in ("baecker/brot", "Word:x", "word:", "word:has space", "x" * 9 + ":y"):
        r = client.post("/v1/me/course/cards", headers=h,
                        json={"cards": [card(bad, NOW)]})
        assert r.status_code == 422, bad
    big = card("word:x", NOW) | {"state": {"note": "x" * 3000}}
    assert client.post("/v1/me/course/cards", headers=h,
                       json={"cards": [big]}).status_code == 422
    assert client.post("/v1/me/course/cards", headers=h,
                       json={"cards": []}).status_code == 422


def test_days_only_grow_and_far_days_are_left_out(client, learners):
    _, h = learner(learners)
    today = NOW.date()
    r = client.post("/v1/me/course/days", headers=h, json={"days": [
        {"day": str(today), "seconds": 300, "live_seconds": 120},
        {"day": str(today - DAY), "seconds": 60}]})
    assert r.json() == {"stored": 2}
    # A smaller count (a phone that saw less) changes nothing; a larger grows.
    client.post("/v1/me/course/days", headers=h, json={"days": [
        {"day": str(today), "seconds": 200, "live_seconds": 240}]})
    # A day far ahead or long ago is left out, the rest kept.
    r = client.post("/v1/me/course/days", headers=h, json={"days": [
        {"day": str(today + 5 * DAY)}, {"day": str(today - 500 * DAY), "seconds": 5}]})
    assert r.json() == {"stored": 0}
    days = client.get("/v1/me/course", headers=h).json()["days"]
    assert days == [{"day": str(today - DAY), "seconds": 60, "live_seconds": 0},
                    {"day": str(today), "seconds": 300, "live_seconds": 240}]
    too_many = {"days": [{"day": str(today - i * DAY)} for i in range(32)]}
    assert client.post("/v1/me/course/days", headers=h, json=too_many).status_code == 422
    assert client.post("/v1/me/course/days", headers=h, json={"days": [
        {"day": str(today), "seconds": 90000}]}).status_code == 422


def test_one_learners_state_is_theirs_alone(client, learners):
    _, mia = learner(learners)
    _, tom = learner(learners)
    client.post("/v1/me/course/cards", headers=mia, json={"cards": [card("word:a/b", NOW)]})
    client.post("/v1/me/course/days", headers=mia,
                json={"days": [{"day": str(NOW.date()), "seconds": 10}]})
    assert client.get("/v1/me/course", headers=tom).json() == {
        "cards": [], "days": [], "words": [], "patterns": []}


def test_the_notebooks_words_and_patterns_to_review(client, learners, notebook,
                                                     course_state):
    who, h = learner(learners, "A1")
    course_state.review_words[who] = [
        ReviewWord(id=7, lemma="Termin", pos="noun", article="der", gloss="appointment",
                   source="asked")]
    notebook.add_mistake(who, "case.accusative", NOW - DAY, occurrences=3, examples=(
        {"said": "Ich habe ein Bruder", "correct": "Ich habe einen Bruder",
         "session_id": "x", "at": NOW.isoformat()},))
    notebook.add_mistake(who, "conjugation.ending", NOW - 2 * DAY, status="improving")
    notebook.add_mistake(who, "gender.noun", NOW - DAY, status="resolved")  # mastered
    notebook.add_mistake(who, "word_order.verb_final", NOW, occurrences=9)  # A2: not yet
    body = client.get("/v1/me/course", headers=h).json()
    assert body["words"] == [{"id": 7, "lemma": "Termin", "pos": "noun", "article": "der",
                              "gloss": "appointment", "source": "asked"}]
    assert [p["key"] for p in body["patterns"]] == ["case.accusative",
                                                    "conjugation.ending"]
    first = body["patterns"][0]
    assert first["status"] == "active" and first["label_de"] == "Akkusativ"
    assert first["examples"] == [{"said": "Ich habe ein Bruder",
                                  "correct": "Ich habe einen Bruder"}]


def test_signed_out_gets_nothing(client):
    assert client.get("/v1/me/course").status_code == 401
    assert client.post("/v1/me/course/cards", json={"cards": []}).status_code == 401


# ---- The SQL ------------------------------------------------------------------------

def sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(),
                            compile_kwargs={"literal_binds": False}))


def test_every_statement_names_the_learner():
    who = uuid4()
    for stmt in (cards_statement(who), days_statement(who, date(2026, 1, 1)),
                 review_words_statement(who), rule_cards_statement(who)):
        assert "learner_id = %(learner_id_1)s" in sql(stmt)
    words = sql(review_words_statement(who))
    assert "source IN" in words and "LIMIT" in words


def test_the_upserts_keep_the_rules():
    who = uuid4()
    cards = sql(store_cards_statement(who, [CardIn(key="word:a/b", state={},
                                                   edited_at=NOW)]))
    assert "ON CONFLICT (learner_id, key) DO UPDATE" in cards
    assert "WHERE learner_course_cards.edited_at < excluded.edited_at" in cards
    days = sql(store_days_statement(who, [DayIn(day=NOW.date(), seconds=1)]))
    assert "ON CONFLICT (learner_id, day) DO UPDATE" in days
    assert "greatest(learner_activity_days.seconds, excluded.seconds)" in days
    assert "greatest(learner_activity_days.live_seconds, excluded.live_seconds)" in days
