"""Every kind of conversation the code knows can be stored. The list in the database
(`tutor_sessions_mode_check`) is one for all features: a migration that replaces it
with a list of its own, and so takes another's kind away, is found here."""

from typing import get_args
from uuid import uuid4

from app.sessions.allowance import Mode

STORE = ("insert into public.tutor_sessions (learner_id, model, voice, level, mode, ended_at) "
         "values ($1, 'gpt-live-1.1', 'cedar', 'A1', $2, now())")


def test_every_kind_of_conversation_can_be_stored(db):
    who = uuid4()
    db.exec("insert into auth.users (id) values ($1)", who)
    db.exec("insert into public.learners (id, level) values ($1, 'A1')", who)
    for mode in get_args(Mode):
        db.exec(STORE, who, mode)
    assert "tutor_sessions_mode_check" in db.fails(STORE, who, "dream")
