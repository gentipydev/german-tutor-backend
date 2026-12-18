"""The topics' SQL, compiled for Postgres without a database: every statement
about a learner names them, so nobody reads or writes anyone else's results
or words."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.topics import repository as repo
from app.topics.schemas import Progress

LEARNER = uuid4()
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)
P = Progress(best_correct=9, best_total=14, last_correct=9, last_total=14, times_done=1,
             first_done_at=AT, last_done_at=AT)


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


READS = {
    "progress": repo.progress_statement(LEARNER),
    "one topic's progress": repo.progress_statement(LEARNER, "baecker"),
    "progress, locked": repo.progress_lock_statement(LEARNER, "baecker"),
    "kept words": repo.saved_words_statement(LEARNER, [("brezel", "noun")]),
}


@pytest.mark.parametrize("name", READS)
def test_every_read_names_the_learner(name):
    text = sql(READS[name])
    assert text.startswith("SELECT ")
    where = text.split("WHERE ", 1)[1]
    assert "learner_id = %(learner_id_1)s::UUID" in where, text
    for word in ("INSERT", "UPDATE", "DELETE"):
        assert word not in text.removesuffix(" FOR UPDATE")


def test_the_lock_is_on_one_row_of_theirs():
    text = sql(READS["progress, locked"])
    assert "learner_topic_progress.topic_id = %(topic_id_1)s" in text
    assert text.endswith("FOR UPDATE")


def test_kept_words_are_only_kept_ones():
    text = sql(READS["kept words"])
    assert "learner_words.saved_at IS NOT NULL" in text
    assert "(learner_words.lemma_key, learner_words.pos) IN" in text


def test_the_insert_is_theirs_and_never_overwrites():
    stmt = repo.insert_progress_statement(LEARNER, "baecker", P)
    text = sql(stmt)
    assert text.startswith("INSERT INTO learner_topic_progress")
    assert "ON CONFLICT (learner_id, topic_id) DO NOTHING" in text
    assert stmt.compile().params["learner_id"] == LEARNER


def test_the_update_is_one_row_of_theirs():
    text = sql(repo.update_progress_statement(LEARNER, "baecker", P))
    assert text.startswith("UPDATE learner_topic_progress SET")
    where = text.split("WHERE ", 1)[1]
    assert "learner_topic_progress.learner_id = %(learner_id_1)s::UUID" in where
    assert "learner_topic_progress.topic_id = %(topic_id_1)s" in where


def test_content_reads_are_the_same_for_everyone_and_only_what_is_live():
    topics = str(repo.live_topics_statement())
    assert "from public.topics_live" in topics and "order by position" in topics
    assert "learner" not in topics
    pieces = str(repo.live_pieces_statement())
    assert "join public.pieces_live" in pieces and "join public.topics_live" in pieces
    assert "order by c.topic_id, c.position" in pieces
    one = repo.live_pieces_statement("baecker")
    assert "where c.topic_id = :topic_id" in str(one)
    assert one.compile().params == {"topic_id": "baecker"}
