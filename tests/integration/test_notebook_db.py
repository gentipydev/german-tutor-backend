"""The notebook of a learner who has only just signed in, on a real database:
every part answers, with nothing in it (NOTEBOOK_HANDOFF.md §2)."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.notebook.repository import SqlNotebookRepository

NOW = datetime.now(UTC)


@pytest.fixture
def new_learner(raw_db, local_sessions):
    """Signed in, never spoken; gone with the test."""
    who = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", who)
    raw_db.exec("insert into public.learners (id) values ($1)", who)
    yield who
    raw_db.exec("delete from auth.users where id = $1", who)


def test_every_part_answers_before_the_first_conversation(local_sessions, new_learner):
    notebook = SqlNotebookRepository(local_sessions)

    async def read():
        return (await notebook.overview(new_learner, NOW),
                await notebook.words(new_learner, saved_only=False, limit=50, before=None),
                await notebook.words(new_learner, saved_only=True, limit=50, before=None),
                await notebook.mistakes(new_learner),
                await notebook.conversations(new_learner, limit=20, before=None),
                await notebook.conversation(new_learner, uuid4()))

    overview, words, saved, mistakes, talks, gone = asyncio.run(read())
    assert (overview.conversations, overview.words, overview.latest) == (0, 0, None)
    assert overview.mistakes == overview.recent == []
    assert words.rows == saved.rows == [] and words.latest_id is None
    assert mistakes == [] and talks.rows == [] and gone is None


def test_a_word_finds_the_conversation_it_came_with(raw_db, local_sessions, new_learner):
    """Its title, and the lines and findings its sentence is taken from."""
    talk, silent = uuid4(), uuid4()
    for id_, title in ((talk, "Brot und Garten"), (silent, None)):
        raw_db.exec(
            "insert into public.tutor_sessions (id, learner_id, model, voice, level, "
            "instructions, analysis_status, title_de, clean_lines) values "
            "($1, $2, 'm', 'v', 'A1', '', 'done', $3, $4::jsonb)",
            id_, new_learner, title,
            '[{"seqs": [0], "speaker": "learner", "text": "Das Brot ist im Ofen."}]')
    raw_db.exec("insert into public.session_turns (session_id, seq, speaker, text) "
                "values ($1, 0, 'learner', 'Das Brot ist im Ofen')", talk)
    raw_db.exec(
        "insert into public.session_findings (session_id, learner_id, turn_seq, ord, kind, "
        "payload) values ($1, $2, 0, 0, 'word', $3::jsonb)", talk, new_learner,
        '{"lemma": "Ofen", "pos": "noun"}')
    for lemma, session in (("Ofen", talk), ("Hallo", silent)):
        raw_db.exec("insert into public.learner_words (learner_id, lemma, lemma_key, pos, "
                    "source, first_session_id) values ($1, $2, lower($2), 'noun', 'taught', $3)",
                    new_learner, lemma, session)

    words = asyncio.run(SqlNotebookRepository(local_sessions).words(
        new_learner, saved_only=False, limit=50, before=None))
    assert {w.lemma for w in words.rows} == {"Ofen", "Hallo"}
    assert list(words.talks) == [talk]
    found = words.talks[talk]
    assert found.title == "Brot und Garten"
    assert found.clean_lines[0]["text"] == "Das Brot ist im Ofen."
    assert [f.payload["lemma"] for f in found.findings] == ["Ofen"]
