"""The calls agreed with the tutor that nobody took (app/learners/missed_calls.py)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.dialects import postgresql

from app.learners.missed_calls import is_kept, past_calls_statement, starts_statement, taken
from app.learners.schemas import History

BERLIN = ZoneInfo("Europe/Berlin")
# Thursday, 18:00 in Berlin.
CALL = datetime(2026, 12, 17, 17, 0, tzinfo=UTC)


@pytest.mark.parametrize("start, is_taken", [
    (CALL, True),
    (CALL - timedelta(minutes=30), True),
    (CALL - timedelta(minutes=31), False),
    (CALL + timedelta(hours=12), True),
    (CALL + timedelta(hours=13), False),
    # The app moved it to Monday, 18:00, because the minutes were used up.
    (datetime(2026, 12, 21, 17, 5, tzinfo=UTC), True),
    (datetime(2026, 12, 21, 9, 0, tzinfo=UTC), False),
    (datetime(2026, 12, 28, 17, 5, tzinfo=UTC), False),
])
def test_a_call_is_taken_around_its_time(start, is_taken):
    assert taken(CALL, [start], BERLIN) is is_taken


def test_the_moved_call_keeps_its_time_of_day_when_the_clocks_change():
    # Friday, 23 October 2026, 18:00 in summer time; the Monday after is winter's.
    call = datetime(2026, 10, 23, 16, 0, tzinfo=UTC)
    assert taken(call, [datetime(2026, 10, 26, 17, 0, tzinfo=UTC)], BERLIN)
    assert not taken(call, [datetime(2026, 10, 26, 16, 0, tzinfo=UTC)], BERLIN)


def test_nobody_came():
    assert not taken(CALL, [], BERLIN)


def test_this_conversation_is_the_agreed_call():
    assert is_kept(CALL, CALL + timedelta(minutes=3))
    assert not is_kept(CALL, CALL - timedelta(hours=2)) and not is_kept(None, CALL)


def test_he_offers_unless_we_know_better():
    assert History().offer_call


def test_only_their_own_calls_are_looked_at():
    from uuid import uuid4
    me = uuid4()
    for statement in (past_calls_statement(me, CALL), starts_statement(me, CALL)):
        q = str(statement.compile(dialect=postgresql.dialect(),
                                  compile_kwargs={"literal_binds": True}))
        assert f"learner_id = '{me}'" in q
