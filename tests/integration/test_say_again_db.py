"""The sentences to say again, on a real database."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.brain.repository import ReviewResult, SqlMemoryRepository
from app.say_again.models import Sentence
from app.say_again.repository import SqlSentences
from app.sessions.forget import SqlTranscripts
from app.tutor.registry import EMMA
from tests.integration.test_forget_db import mia, talk  # noqa: F401 (a fixture)

NOW = datetime.now(UTC)
TWO = [Sentence("plural.noun", "zwei Buch", "Ich habe zwei Bücher."),
       Sentence("gender.noun", "der Brot", "Das Brot ist gut.")]


def test_from_the_review_to_the_next_conversation(raw_db, local_sessions, mia):  # noqa: F811
    sid = talk(raw_db, mia, NOW - timedelta(minutes=1), "running")
    brain, repo = SqlMemoryRepository(local_sessions), SqlSentences(local_sessions)

    async def scenario() -> None:
        assert await brain.apply_review(sid, mia, ReviewResult("s", "n", sentences=TWO), NOW,
                                        1, None)
        assert [k.sentence for k in await repo.of(mia, sid)] == [s.sentence for s in TWO]
        assert await repo.of(uuid4(), sid) == []
        assert await repo.claim(uuid4(), sid) is None
        reading = await repo.claim(mia, sid)
        assert (reading.tutor, reading.voice) == (EMMA, "marin")
        assert [k.ord for k in reading.sentences] == [0, 1]
        assert await repo.claim(mia, sid) is None
        await repo.read(sid, 0, b"\x01\x02", 4)
        await repo.read(sid, 1, None)
        first, second = await repo.of(mia, sid)
        assert (first.voice, first.clip, first.clip_samples) == ("ready", b"\x01\x02", 4)
        assert (second.voice, second.clip) == ("none", None)

        assert (await brain.load(mia)).say_again is None
        assert await repo.practised(mia, sid, 1)
        assert not await repo.practised(uuid4(), sid, 1)
        assert (await brain.load(mia)).say_again == TWO[1].sentence

    asyncio.run(scenario())
    talk(raw_db, mia, NOW + timedelta(minutes=9), started=NOW + timedelta(minutes=5))
    # Once the next conversation has begun, it isn't brought back again.
    assert asyncio.run(brain.load(mia)).say_again is None


def test_a_reading_lost_with_its_server_is_tried_once_more(raw_db, local_sessions, mia):  # noqa: F811
    sid = talk(raw_db, mia, NOW, "running")
    repo = SqlSentences(local_sessions)
    asyncio.run(SqlMemoryRepository(local_sessions).apply_review(
        sid, mia, ReviewResult("s", "n", sentences=TWO[:1]), NOW, 1, None))
    for lost in (True, True, False):
        assert (asyncio.run(repo.claim(mia, sid)) is not None) is lost
        raw_db.exec("update public.session_sentences set voice_at = now() - interval '1 hour' "
                    "where session_id = $1", sid)


def test_the_sound_goes_with_the_wording(raw_db, local_sessions, mia):  # noqa: F811
    keep = timedelta(days=30)
    sid = talk(raw_db, mia, NOW - keep - timedelta(hours=1), "running")
    repo = SqlSentences(local_sessions)

    async def scenario() -> None:
        await SqlMemoryRepository(local_sessions).apply_review(
            sid, mia, ReviewResult("s", "n", sentences=TWO[:1]), NOW, 1, None)
        await repo.claim(mia, sid)
        await repo.read(sid, 0, b"\x01", 2)
        await SqlTranscripts(local_sessions).forget(NOW, keep)
        [k] = await repo.of(mia, sid)
        assert (k.sentence, k.voice, k.clip) == (TWO[0].sentence, "none", None)

    asyncio.run(scenario())
