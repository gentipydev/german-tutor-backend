"""The notebook's SQL, compiled for Postgres without a database: every
statement names the learner, so nobody reads anyone else's notebook."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.notebook import repository as repo

LEARNER = uuid4()
SESSION = uuid4()
AT = datetime(2026, 12, 9, 12, tzinfo=UTC)


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


STATEMENTS = {
    "totals": repo.totals_statement(LEARNER),
    "word totals": repo.word_totals_statement(LEARNER),
    "latest": repo.latest_statement(LEARNER),
    "latest done": repo.latest_statement(LEARNER, done=True),
    "recent": repo.recent_statement(LEARNER, AT),
    "mistakes": repo.mistakes_statement(LEARNER),
    "words": repo.words_statement(LEARNER, saved_only=False, limit=100, before=None),
    "saved words, page 2": repo.words_statement(LEARNER, saved_only=True, limit=100,
                                                before=(AT, 17)),
    "conversations": repo.conversations_statement(LEARNER, limit=20, before=None),
    "conversations, page 2": repo.conversations_statement(LEARNER, limit=20,
                                                          before=(AT, SESSION)),
    "word talks": repo.word_talks_statement(LEARNER, [SESSION]),
    "page findings": repo.page_findings_statement(LEARNER, [SESSION]),
    "saved during": repo.saved_words_statement(LEARNER, [SESSION]),
    "session": repo.session_statement(LEARNER, SESSION),
    "turns": repo.turns_statement(LEARNER, SESSION),
    "session findings": repo.session_findings_statement(LEARNER, SESSION),
}


@pytest.mark.parametrize("name", STATEMENTS)
def test_every_statement_reads_only_the_learners_rows(name):
    text = sql(STATEMENTS[name])
    assert text.startswith("SELECT ")
    where = text.split("WHERE ", 1)[1]
    assert "learner_id = %(learner_id_1)s::UUID" in where, text
    for word in ("INSERT", "UPDATE", "DELETE"):
        assert word not in text


def test_a_conversation_needs_a_word_from_the_learner():
    for name in ("totals", "latest", "recent", "conversations", "session", "word talks"):
        text = sql(STATEMENTS[name])
        assert "EXISTS (SELECT session_turns.id" in text, name
        assert "session_turns.session_id = tutor_sessions.id" in text, name
        assert "session_turns.speaker = %(speaker_1)s" in text, name


def test_pages_are_keyset_newest_first():
    words = sql(STATEMENTS["saved words, page 2"])
    assert "(learner_words.last_seen_at, learner_words.id) < (" in words
    assert "learner_words.saved_at IS NOT NULL" in words
    assert "ORDER BY learner_words.last_seen_at DESC, learner_words.id DESC" in words
    assert "LIMIT %(param_3)s" in words
    talks = sql(STATEMENTS["conversations, page 2"])
    assert "(tutor_sessions.started_at, tutor_sessions.id) < (" in talks
    assert "ORDER BY tutor_sessions.started_at DESC, tutor_sessions.id DESC" in talks
    assert "OFFSET" not in words + talks
    # One more than a page, to know whether there is another.
    assert repo.words_statement(LEARNER, saved_only=False, limit=100,
                                before=None).compile().params["param_1"] == 101


def test_the_counts_for_a_page_are_one_query():
    text = sql(STATEMENTS["page findings"])
    assert "session_findings.session_id IN (__[POSTCOMPILE_session_id_1])" in text
    assert "session_findings.kind IN (__[POSTCOMPILE_kind_1])" in text


def test_nothing_private_is_ever_selected():
    every = " ".join(sql(s) for s in STATEMENTS.values())
    for column in ("instructions", "summary", "notes_for_next_time", "upstream_session_id",
                   "tutor_sessions.model", "voice", "session_findings.model"):
        assert column not in every, column


def test_words_saved_during_a_conversation_go_by_when_they_were_saved():
    text = sql(STATEMENTS["saved during"])
    assert "learner_words.saved_at >= tutor_sessions.started_at" in text
    assert ("learner_words.saved_at <= coalesce(tutor_sessions.ended_at, "
            "tutor_sessions.started_at + %(started_at_1)s) + %(coalesce_1)s") in text
    assert "first_session_id" not in text


def test_a_call_with_no_end_yet_is_read_with_its_last_turn():
    text = sql(STATEMENTS["recent"])
    assert "max(session_turns.created_at)" in text and "AS last_turn_at" in text
    assert "tutor_sessions.ended_at IS NULL AND tutor_sessions.started_at >=" in text
