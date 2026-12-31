"""Written conversations on a real database: a message counts once, one conversation is
open, and nothing that looks at calls takes one for a call."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.repository import SqlMemoryRepository
from app.chat.models import Talk
from app.chat.repository import NewLines, SqlChats
from app.core.idempotency import Idem, KeyReused, fingerprint
from app.learners.repository import SqlLearnerRepository
from app.learners.schemas import CefrLevel, Learner, LearnerPatch, LevelStep
from app.notebook.repository import SqlNotebookRepository
from app.sessions.allowance import SqlCallLog, week_of
from app.sessions.forget import SqlTranscripts
from app.tutor.registry import EMMA, NICO

NOW = datetime.now(UTC)
QUIET = timedelta(hours=3)


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners, gone again afterwards."""
    if raw_db.val("select to_regclass('public.answer_reports')") is None:
        pytest.skip("the local database has no text talk yet: supabase db reset")
    ids = uuid4(), uuid4()
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id, level) values ($1, 'A2')", who)
    yield tuple(Learner(id=i, level=CefrLevel.A2) for i in ids)
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


def new_talk(tutor=NICO) -> Talk:
    return Talk(uuid4(), f"{tutor.opening} and this is a chat.")


def idem(who, key: str, text: str) -> Idem:
    return Idem(who.id, key, fingerprint("POST", "/me/chat/messages", {"text": text}))


def keep(chats, who, talk, text, answer="Schön!", at=NOW, key=None, opening=None):
    return chats.keep(who, NewLines(talk, at, text, answer, opening),
                      idem(who, key or f"key-{uuid4()}", text),
                      at + timedelta(seconds=2), model="gpt-6-luna", review=True)


def test_a_message_counts_once_and_belongs_to_one_conversation(raw_db, local_sessions, two):
    mia, ben = two
    chats = SqlChats(local_sessions)

    async def scenario() -> None:
        assert await chats.open(mia.id) is None
        first = await keep(chats, mia, new_talk(), "Hallo Nico!", key="message-1",
                           opening="Hallo, Mia!")
        assert (first.message.seq, first.answer.seq) == (1, 2)
        # Sent again: what was stored, also with another answer in hand.
        again = await keep(chats, mia, new_talk(), "Hallo Nico!", "Etwas anderes.",
                           key="message-1")
        assert again == first == await chats.kept(idem(mia, "message-1", "Hallo Nico!"))
        with pytest.raises(KeyReused):
            await chats.kept(idem(mia, "message-1", "Tschüss!"))
        assert await chats.kept(idem(ben, "message-1", "Hallo Nico!")) is None

        talk = await chats.open(mia.id)
        assert (talk.id, talk.tutor) == (first.session_id, NICO)
        assert [(x.seq, x.speaker, x.text) for x in talk.lines] == [
            (0, "tutor", "Hallo, Mia!"), (1, "learner", "Hallo Nico!"), (2, "tutor", "Schön!")]
        assert talk.lines[-1].at == NOW + timedelta(seconds=2)
        second = await keep(chats, mia, talk, "Wie geht es dir?")
        assert (second.session_id, second.message.seq) == (first.session_id, 3)
        assert await chats.written_since(mia.id, NOW - QUIET) == 2
        assert await chats.written_since(mia.id, NOW + QUIET) == 0
        assert await chats.written_since(ben.id, NOW - QUIET) == 0

        # The other tutor: a new conversation, and the first one ends at its last line.
        await keep(chats, mia, new_talk(EMMA), "Hallo Emma!", at=NOW + timedelta(hours=1))
        assert (await chats.open(mia.id)).tutor == EMMA
        shown = await chats.shown(mia.id, NICO)
        assert [x.text for _, x in shown.lines][-2:] == ["Wie geht es dir?", "Schön!"]
        assert not shown.open and (await chats.shown(mia.id, EMMA)).open

    asyncio.run(scenario())
    rows = raw_db.rows("select mode, billed_seconds, analysis_status, end_reason, ended_at "
                       "from public.tutor_sessions where learner_id = $1 order by started_at",
                       mia.id)
    assert [(r["mode"], r["billed_seconds"], r["analysis_status"]) for r in rows] == [
        ("text", 0, "pending")] * 2
    assert (rows[0]["end_reason"], rows[0]["ended_at"]) == ("idle", NOW + timedelta(seconds=2))
    assert rows[1]["ended_at"] is None


def test_two_at_once_open_one_conversation(raw_db, local_sessions, two):
    mia, _ = two
    chats = SqlChats(local_sessions)

    async def scenario() -> None:
        kept = await asyncio.gather(*(keep(chats, mia, new_talk(), "Hallo!", f"Antwort {i}",
                                           key="message-1") for i in range(4)))
        assert len({(k.session_id, k.answer.text) for k in kept}) == 1
        # Different messages, each with a prompt of its own: one after the other.
        await asyncio.gather(*(keep(chats, mia, new_talk(), f"Nummer {i}") for i in range(3)))

    asyncio.run(scenario())
    assert raw_db.val("select count(*) from public.tutor_sessions where learner_id = $1 "
                      "and ended_at is null", mia.id) == 1
    assert raw_db.val("select count(*) from public.session_turns t join public.tutor_sessions s "
                      "on s.id = t.session_id where s.learner_id = $1", mia.id) == 8


def test_it_ends_when_nobody_writes_and_then_waits_for_its_review(local_sessions, two):
    mia, ben = two
    chats, memories = SqlChats(local_sessions), SqlMemoryRepository(local_sessions)
    long_ago = NOW - timedelta(hours=5)

    async def scenario() -> None:
        quiet = await keep(chats, mia, new_talk(), "Hallo!", at=long_ago)
        going_on = await keep(chats, ben, new_talk(), "Hallo!", at=long_ago)
        await keep(chats, ben, await chats.open(ben.id), "Bist du da?", at=NOW)
        # Open for hours, and no lost call.
        assert not {quiet.session_id, going_on.session_id} & {*await memories.stale(1000)}
        await chats.close_quiet(NOW - QUIET)
        assert await chats.open(mia.id) is None and await chats.open(ben.id) is not None
        waiting = {*await memories.stale(1000)}
        assert quiet.session_id in waiting and going_on.session_id not in waiting
        assert (await memories.load_session(quiet.session_id)).written is True
        # A message that was on its way meanwhile begins a new one, with the same prompt.
        late = await keep(chats, mia, Talk(quiet.session_id, new_talk().instructions), "Da!")
        assert late.session_id != quiet.session_id and late.message.seq == 0

    asyncio.run(scenario())


@pytest.mark.parametrize("source", [None, "course", "tutor"])
def test_a_new_level_ends_it(raw_db, local_sessions, two, source):
    mia, ben = two
    chats, memories = SqlChats(local_sessions), SqlMemoryRepository(local_sessions)
    learners, at_first = SqlLearnerRepository(local_sessions), NOW - timedelta(hours=1)

    async def scenario() -> None:
        begun = {who.id: (await keep(chats, who, new_talk(), "Hallo!", at=at_first)).session_id
                 for who in two}
        # Their level once more, another setting, an edit from before their last one.
        for same, at in (({"level": "A2"}, None), ({"topics": ["food"]}, None),
                         ({"level": "A1"}, NOW - timedelta(days=1))):
            who = await learners.update(mia.id, LearnerPatch(**same), edited_at=at)
            assert (await chats.open(mia.id)).is_for(mia)
        open_one = await chats.open(mia.id)
        patch = {"level": "B1"} | ({"level_source": source} if source else {})
        if source == "tutor":  # a level suggested to them, first refused and then taken
            offer = who.offered(LevelStep.UP, CefrLevel.B1).name
            no, yes = ({"level_offer": {"offer": f"{offer[:-1]}{i}", "taken": bool(i)}}
                       for i in range(2))
            await learners.update(mia.id, LearnerPatch(preferences=no))
            assert (await chats.open(mia.id)).is_for(mia)
            patch["preferences"] = yes
        now = await learners.update(mia.id, LearnerPatch(**patch))
        assert (now.level, now.level_source) == ("B1", source or "self_reported")
        assert await chats.open(mia.id) is None and await chats.open(ben.id) is not None
        waiting = {*await memories.stale(1000)}  # its review is next
        assert begun[mia.id] in waiting and begun[ben.id] not in waiting
        # An answer that was on its way just then is kept, and nothing goes on from it.
        late = await keep(chats, mia, open_one, "Da!")
        assert late.session_id != open_one.id
        assert (left := await chats.open(mia.id)).level == "A2" and not left.is_for(now)

    asyncio.run(scenario())
    assert raw_db.rows("select end_reason, ended_at from public.tutor_sessions "
                       "where learner_id = $1 order by started_at limit 1", mia.id) == [
        {"end_reason": "idle", "ended_at": at_first + timedelta(seconds=2)}]


def test_changes_and_messages_at_the_same_moment(raw_db, local_sessions, two):
    """From two phones, each with its key: one after the other, whoever is first. Else each
    held what the other needed, and one of them failed."""
    mia, _ = two
    chats, learners = SqlChats(local_sessions), SqlLearnerRepository(local_sessions)
    changes = {"level": "B1"}, {"level": "A2"}, {"topics": ["food"]}, {"topics": ["music"]}

    async def scenario() -> None:
        for _ in range(4):
            await keep(chats, mia, new_talk(), "Hallo!")
            await asyncio.gather(
                *(keep(chats, mia, new_talk(EMMA), f"Nummer {i}") for i in range(2)),
                *(learners.update(mia.id, LearnerPatch(**change), idem=Idem(
                    mia.id, f"key-{uuid4()}", fingerprint("PATCH", "/me", change)))
                  for change in changes))

    asyncio.run(scenario())
    assert raw_db.val("select count(*) from public.session_turns t join public.tutor_sessions s "
                      "on s.id = t.session_id where s.learner_id = $1", mia.id) == 4 * 3 * 2


def test_it_is_not_a_call(raw_db, local_sessions, two):
    mia, _ = two
    chats, learners = SqlChats(local_sessions), SqlLearnerRepository(local_sessions)
    memories, notebook = SqlMemoryRepository(local_sessions), SqlNotebookRepository(local_sessions)
    agreed = NOW + timedelta(minutes=5)
    call = raw_db.val(
        "insert into public.tutor_sessions (learner_id, started_at, ended_at, billed_seconds, "
        "model, voice, level) values ($1, $2, $2, 0, 'm', 'cedar', 'A2') returning id",
        mia.id, NOW - timedelta(days=1))

    async def scenario() -> None:
        await memories.plan_call(mia.id, call, agreed, NOW - timedelta(days=1))
        kept = await keep(chats, mia, new_talk(), "Hallo!", at=NOW - timedelta(minutes=5))
        history = await learners.history(mia.id)
        # Written shortly before the agreed call: the tutor still asks his question then.
        assert history.call_at == agreed
        assert history.sessions == 2  # but they know each other from it
        assert history.last_started_at == NOW - timedelta(minutes=5)
        assert (await learners.just_agreed(mia.id, NOW)).at == agreed
        talks = await notebook.conversations(mia.id, limit=1, before=None)
        assert [(r.id, r.written, r.billed_seconds) for r in talks.rows][0] == (
            kept.session_id, True, 0.0)

    asyncio.run(scenario())


def test_it_uses_no_live_minutes(local_sessions, two):
    """An open one that began a moment ago looks like a running call, but for its mode."""
    mia, _ = two
    chats, log = SqlChats(local_sessions), SqlCallLog(local_sessions, longest=900.0)

    async def scenario() -> None:
        kept = await keep(chats, mia, new_talk(), "Hallo!", at=NOW - timedelta(minutes=5))
        used = await log.used(mia.id, week_of(mia, NOW), NOW)
        assert (used.period, used.today) == (0.0, 0.0)
        assert await log.call(mia.id, kept.session_id) is None  # no recap card of a call

    asyncio.run(scenario())


def test_an_answer_is_reported_with_its_words(raw_db, local_sessions, two):
    mia, ben = two
    chats = SqlChats(local_sessions)

    async def scenario() -> None:
        kept = await keep(chats, mia, new_talk(), "Hallo!", "Der Auto ist schön.",
                          at=NOW - timedelta(days=40), key="message-1")
        at = kept.session_id
        assert await chats.report(ben.id, at, 1, "wrong") is False
        assert await chats.report(mia.id, at, 0, "wrong") is False  # their own message
        assert await chats.report(mia.id, at, 1, "wrong") is True
        assert await chats.report(mia.id, at, 1, "other") is True
        assert (await chats.shown(mia.id, NICO)).reported == {(at, 1)}
        # The words of old conversations are forgotten, also of one that never ended:
        # nothing is left on the page, the report stays.
        await SqlTranscripts(local_sessions).forget(NOW, timedelta(days=30))
        assert (await chats.shown(mia.id, NICO)).lines == ()
        # Its key only knew where they were: it brings none of them back.
        again = await chats.kept(idem(mia, "message-1", "Hallo!"))
        assert (again.message.seq, again.answer.seq) == (0, 1)
        assert (again.message.text, again.answer.text) == ("", "")

    asyncio.run(scenario())
    assert raw_db.rows("select reason, answer from public.answer_reports "
                       "where learner_id = $1", mia.id) == [
        {"reason": "wrong", "answer": "Der Auto ist schön."}]
    # It goes with the account.
    raw_db.exec("delete from auth.users where id = $1", mia.id)
    assert raw_db.val("select count(*) from public.answer_reports where learner_id = $1",
                      mia.id) == 0
