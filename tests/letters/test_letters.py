"""The exam letter's routes, with letters in memory."""

import time
from dataclasses import replace
from datetime import timedelta

import pytest

from app.letters.repository import LEFT_BEHIND, MAX_ATTEMPTS, utc_now
from tests.letters.conftest import LETTER, review


def until(what, seconds: float = 3.0):
    """Waits until `what()` is true: the marking goes on in the background."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := what():
            return got
        time.sleep(0.01)
    raise AssertionError("it never happened")


def result(phone, letter_id: str, status: str = "marked") -> dict:
    def look():
        got = phone.letter(letter_id).json()
        return got if got["status"] == status else None
    return until(look)


def test_the_page_before_the_first_letter(mia):
    page = mia.page()
    assert [t["id"] for t in page["tasks"]] == ["geburtstag", "kurs"]
    assert set(page["tasks"][0]) == {"id", "to", "situation", "write", "points"}
    assert (page["left"], page["letters"], page["minutes"]) == (1, [], 30)
    assert (page["most"], page["b1_from"], page["a2_from"]) == (20, 15, 7)


def test_a_letter_and_its_result(mia, letters):
    r = mia.hand_in()
    assert r.status_code == 202, r.text
    handed = r.json()
    assert handed["status"] in ("waiting", "marking") and handed["sheet"] is None
    got = result(mia, handed["id"])
    assert (got["points"], got["roughly"], got["text"], got["to"]) == (
        16, "ungefähr B1", LETTER, "Frau Berger")
    assert [c["key"] for c in got["sheet"]["criteria"]] == [
        "task", "communication", "correctness", "vocabulary"]
    assert [p["done"] for p in got["task_points"]] == ["clear"] * 3 + ["helped"]
    assert [LETTER[m["start"]:m["end"]] for m in got["marks"]] == [
        "mit mein Sohn", "Am Mittwoch ich bin"]
    assert got["again"] is False

    # The mistakes are in their memory, as those of a conversation are.
    memory = letters.memory[mia.id]
    assert {k: (s.occurrences, s.status, s.last_session_id) for k, s in memory.items()} == {
        "case.dative_preposition": (1, "active", None),
        "word_order.verb_second": (1, "active", None)}

    page = mia.page()
    assert page["left"] == 0 and [t["id"] for t in page["tasks"]] == ["pakete", "jacke"]
    (brief,) = page["letters"]
    assert (brief["points"], brief["to"]) == (16, "Frau Berger")
    assert "text" not in brief and "sheet" not in brief


def test_sent_twice_it_counts_and_is_marked_once(mia, model, letters):
    first = mia.hand_in(key="letter-0001").json()
    second = mia.hand_in(key="letter-0001", seconds=901)
    assert second.status_code == 202 and second.json()["id"] == first["id"]
    result(mia, first["id"])
    assert mia.hand_in(key="letter-0001").json()["status"] == "marked"
    assert len(letters.letters) == 1 and len(model.read) == 1
    assert mia.hand_in(LETTER + " Danke!", key="letter-0001").status_code == 422


def test_one_is_free(mia, api):
    result(mia, mia.hand_in().json()["id"])
    r = mia.hand_in(task="pakete")
    assert r.status_code == 402


@pytest.mark.parametrize("config", [{"features": "letters", "letters_free": 3}])
def test_more_when_they_have_more(mia, config):
    assert mia.page()["left"] == 3
    result(mia, mia.hand_in().json()["id"])
    assert mia.hand_in(task="pakete").status_code == 202
    assert mia.page()["left"] == 1


def test_one_that_cannot_be_marked_costs_nothing(mia, model):
    model.reviews = [TimeoutError(), TimeoutError()]
    letter_id = mia.hand_in().json()["id"]
    failed = result(mia, letter_id, "failed")
    assert failed["again"] is True and failed["sheet"] is None and failed["text"] == LETTER
    assert mia.page()["left"] == 1
    assert mia.again(letter_id).status_code == 202
    assert result(mia, letter_id)["points"] == 16
    assert mia.page()["left"] == 0
    # Marked once: asking again changes nothing.
    assert mia.again(letter_id).json()["status"] == "marked"
    assert len(model.read) == 3


def test_it_is_not_tried_for_ever(mia, model, letters):
    model.reviews = [TimeoutError()] * 40
    letter_id = mia.hand_in().json()["id"]
    offered = []
    for _ in range(MAX_ATTEMPTS + 2):
        offered.append(result(mia, letter_id, "failed")["again"])
        mia.again(letter_id)
    failed = result(mia, letter_id, "failed")
    assert len(model.read) == 2 * MAX_ATTEMPTS
    # Another try is offered as long as there is one, and it has cost nothing.
    assert offered == [True] * (MAX_ATTEMPTS - 1) + [False] * 3 and failed["again"] is False
    assert failed["text"] == LETTER and mia.page()["left"] == 1


@pytest.mark.parametrize("status", ["waiting", "marking"])
def test_one_whose_last_try_a_server_took_with_it_is_given_up(mia, letters, status):
    """It would be "being marked" for ever, count as the free one, and never be forgotten."""
    import asyncio
    letter_id = mia.hand_in().json()["id"]
    result(mia, letter_id)
    (found,) = letters.letters.values()
    now = utc_now()
    for since, then in ((timedelta(seconds=30), status), (LEFT_BEHIND * 2, "failed")):
        letters.letters[found.id] = replace(found, status=status, sheet=None, points=[], marks=[],
                                            attempts=MAX_ATTEMPTS, touched_at=now - since)
        assert asyncio.run(letters.left_behind(now)) == []
        assert mia.letter(letter_id).json()["status"] == then
    assert mia.page()["left"] == 1 and mia.letter(letter_id).json()["again"] is False


def test_nobody_reads_anothers(mia, phone_of, model):
    model.reviews = [TimeoutError(), TimeoutError()]
    letter_id = mia.hand_in().json()["id"]
    result(mia, letter_id, "failed")
    ben = phone_of()
    assert ben.letter(letter_id).status_code == 404
    assert ben.again(letter_id).status_code == 404
    assert ben.page()["letters"] == []
    assert mia.letter(letter_id).json()["status"] == "failed"


def test_what_is_refused(mia, api):
    assert mia.hand_in("Hallo, ich komme nicht.").status_code == 422  # too short
    assert mia.hand_in(task="heizung").status_code == 422  # no such task
    assert mia.hand_in("wort " * 700).status_code == 422  # too long
    assert api.post("/v1/me/letters", json={"task": "kurs", "text": LETTER, "seconds": 1},
                    headers=mia.headers).status_code == 422  # no key
    assert mia.page()["left"] == 1


@pytest.mark.parametrize("config", [{"features": ""}, {"features": "chat"}])
def test_switched_off_nothing_of_it_is_there(mia, config):
    assert mia.hand_in().status_code == 404
    assert mia.letter("00000000-0000-4000-8000-000000000001").status_code == 404
    assert mia.client.get("/v1/me/letters", headers=mia.headers).status_code == 404


def test_more_than_half_an_hour_is_half_an_hour(mia):
    assert mia.hand_in(seconds=4000).json()["seconds"] == 1800


def test_what_a_stopped_server_left_behind_is_marked(mia, letters, model, api):
    """(The loop itself runs from app/main.py; here one pass of it.)"""
    from app.brain.review import Jobs
    from app.grammar.cards import GrammarCache, InMemoryGrammar
    from app.letters.desk import Desk
    from tests.conftest import settings

    letter_id = mia.hand_in().json()["id"]
    result(mia, letter_id)
    (found,) = letters.letters.values()
    now = utc_now()
    letters.memory.clear()

    async def one_pass(status: str, since: timedelta) -> int:
        letters.letters[found.id] = replace(found, status=status, sheet=None,
                                            touched_at=now - since)
        jobs = Jobs()
        desk = Desk(settings(), letters, model, jobs, InMemoryGrammar([]), GrammarCache())
        n = await desk.left_behind()
        await jobs.drain(5)
        return n

    import asyncio
    late = LEFT_BEHIND + timedelta(seconds=1)
    assert asyncio.run(one_pass("marking", timedelta(seconds=30))) == 0  # still at work
    assert asyncio.run(one_pass("failed", late)) == 0  # the learner decides
    assert asyncio.run(one_pass("marking", late)) == 1
    assert letters.letters[found.id].status == "marked"
    assert asyncio.run(one_pass("waiting", late)) == 1
    assert letters.letters[found.id].status == "marked"


def test_a_result_that_comes_too_late_is_left_out(mia, letters, model):
    """Another try has the letter by now: only one result is kept and folded."""
    import asyncio

    from app.learners.schemas import Learner
    from app.letters.marking import mark
    from app.letters.tasks import task_of
    from tests.conftest import settings

    result(mia, mia.hand_in().json()["id"])
    (done,) = letters.letters.values()
    learner = Learner(id=mia.id)

    async def late() -> bool:
        marked = await mark(model, settings(), learner, task_of("kurs"), LETTER)
        return await letters.keep(replace(done, status="marking", attempts=0), learner,
                                  marked, utc_now())
    model.reviews = [review("missing", "missing", "missing", "missing")]
    assert asyncio.run(late()) is False
    assert mia.letter(str(done.id)).json()["points"] == 16
    assert letters.memory[mia.id]["case.dative_preposition"].occurrences == 1
