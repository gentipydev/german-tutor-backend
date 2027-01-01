"""What the tutor remembers of a learner's life, on a real database."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.appointments.models import Appointment
from app.appointments.repository import SqlAppointments
from app.brain.repository import ReviewResult, SqlMemoryRepository
from app.chat.models import Talk
from app.chat.repository import NewLines, SqlChats
from app.core.idempotency import Idem, fingerprint
from app.facts.models import Fact, new_fact
from app.facts.repository import MOST_KEPT, SqlFacts
from app.learners.repository import SqlLearnerRepository
from app.learners.schemas import Learner, LearnerPatch
from app.tutor.registry import NICO

NOW = datetime.now(UTC)


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners, gone again afterwards."""
    if raw_db.val("select to_regclass('public.learner_facts')") is None:
        pytest.skip("the local database has no facts yet: supabase db reset")
    ids = uuid4(), uuid4()
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id) values ($1)", who)
    yield ids
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


def likes(text: str, minute: int = 0) -> Fact:
    return new_fact("likes", text, NOW + timedelta(minutes=minute))


def test_kept_replaced_and_asked(local_sessions, two):
    mia, ben = two
    facts = SqlFacts(local_sessions)
    cafe = new_fact("work", "Arbeitet in einem Café", NOW)
    visit = new_fact("plan", "Bekommt Besuch", NOW, happens_at=NOW + timedelta(days=2),
                     day_only=True)
    theirs = new_fact("appointment", "Termin beim Arzt", NOW, happens_at=NOW + timedelta(days=1),
                      ours=True)
    bakery = new_fact("work", "Arbeitet in einer Bäckerei", NOW + timedelta(minutes=5))

    async def scenario() -> None:
        await facts.learn(mia, [cafe, visit, theirs])
        await facts.learn(ben, [likes("Kocht gern")])
        # Another's fact and an appointment can't be replaced this way.
        bens = (await facts.of(ben, NOW))[0]
        await facts.learn(mia, [bakery], [cafe.id, theirs.id, bens.id])
        mine = {f.id: f for f in await facts.of(mia, NOW)}
        assert set(mine) == {bakery.id, visit.id, theirs.id}
        assert (mine[visit.id].happens_at, mine[visit.id].day_only) == (visit.happens_at, True)
        assert [f.text_de for f in await facts.of(ben, NOW)] == ["Kocht gern"]
        await facts.asked(mia, bakery.id, NOW)
        assert {f.id: f.asked_at for f in await facts.of(mia, NOW)}[bakery.id] == NOW

    asyncio.run(scenario())


def test_the_oldest_go_when_it_gets_too_much_but_no_appointment(local_sessions, two):
    mia, ben = two
    facts = SqlFacts(local_sessions)
    theirs = new_fact("appointment", "Termin bei der Bank", NOW - timedelta(days=1),
                      happens_at=NOW + timedelta(days=1), ours=True)

    async def scenario() -> None:
        await facts.learn(ben, [likes("Kocht gern", -99)])
        await facts.learn(mia, [theirs, *(likes(f"Mag Nummer {n}", n) for n in range(MOST_KEPT))])
        await facts.learn(mia, [likes("Mag Tee", 98), likes("Mag Brot", 99)])
        left = {f.text_de for f in await facts.of(mia, NOW)}
        assert len(left) == MOST_KEPT + 1
        assert {"Termin bei der Bank", "Mag Tee", "Mag Brot", "Mag Nummer 2"} <= left
        assert not {"Mag Nummer 0", "Mag Nummer 1"} & left
        assert len(await facts.of(ben, NOW)) == 1

    asyncio.run(scenario())


def test_an_account_that_is_gone_is_remembered_nowhere(raw_db, local_sessions, two):
    mia, _ = two
    raw_db.exec("delete from auth.users where id = $1", mia)
    asyncio.run(SqlFacts(local_sessions).learn(mia, [likes("Kocht gern")]))
    assert raw_db.val("select count(*) from public.learner_facts where learner_id = $1", mia) == 0


# ---- What is deleted is gone (app/facts/forget.py) ------------------------------------

SPOKE, ITS_ID = "They spoke at about A2 today.", uuid4()


def talked(raw_db, who: UUID, ago: timedelta, **more) -> UUID:
    """A conversation of theirs, as the review left it."""
    row = {"id": uuid4(), "learner_id": who, "started_at": NOW - ago,
           "ended_at": NOW - ago + timedelta(minutes=5), "model": "m", "voice": "v",
           "level": "A2", "instructions": f"{NICO.opening} You two talk.",
           "analysis_status": "done", "summary": "They move to Leipzig on Saturday.",
           "notes_for_next_time": f"Ask how the move went. {SPOKE}"} | more
    names = list(row)
    raw_db.exec(f"insert into public.tutor_sessions ({', '.join(names)}) values "
                f"({', '.join(f'${n}' for n in range(1, len(names) + 1))})", *row.values())
    return row["id"]


def write(chats: SqlChats, who: UUID, talk: Talk, text: str, at: datetime):
    return chats.keep(Learner(id=who), NewLines(talk, at, text, "Schön!"),
                      Idem(who, f"key-{uuid4()}", fingerprint("POST", "/", {"text": text})),
                      at + timedelta(seconds=2), model="m", review=True)


@pytest.mark.parametrize("what", ["a fact", "an appointment", "an appointment in the list"])
def test_nothing_names_it_to_him_any_more(raw_db, local_sessions, two, what):
    mia, ben = two
    facts, theirs = SqlFacts(local_sessions), SqlAppointments(local_sessions)
    chats, learners = SqlChats(local_sessions), SqlLearnerRepository(local_sessions)
    before = [talked(raw_db, mia, timedelta(days=3)),
              talked(raw_db, mia, timedelta(days=1), notes_for_next_time="Ask about Leipzig.",
                     next_call_at=NOW + timedelta(days=1), next_question="Wie war der Umzug?"),
              talked(raw_db, mia, timedelta(hours=9), summary=None, notes_for_next_time=None,
                     analysis_status="skipped")]
    his = talked(raw_db, ben, timedelta(days=1))
    move = new_fact("plan", "Zieht nach Leipzig um", NOW, happens_at=NOW + timedelta(days=2))
    fact = new_fact("appointment", "Termin beim Arzt", NOW, happens_at=NOW + timedelta(days=2),
                    ours=True)
    doctor = Appointment(uuid4(), "arzt", fact)

    async def scenario() -> None:
        await facts.learn(mia, [move])
        await theirs.put(mia, doctor, NOW)
        for who in two:
            await write(chats, who, Talk(uuid4(), f"{NICO.opening} You write."), "Hallo!", NOW)
        gone = {"a fact": lambda: facts.delete(mia, move.id),
                "an appointment": lambda: theirs.delete(mia, doctor.id),
                "an appointment in the list": lambda: facts.delete(mia, fact.id)}[what]
        # What isn't there takes nothing with it.
        assert not await facts.delete(mia, uuid4())
        assert (await learners.history(mia)).last_notes == "Ask about Leipzig."
        assert await gone()
        assert len(await facts.of(mia, NOW)) == 1
        # The conversation in writing is over, at its last line; the next message begins one.
        assert await chats.open(mia) is None and await chats.open(ben) is not None
        history = await learners.history(mia)
        assert (history.last_notes, history.says_more) == ("", False)
        assert (history.call_at, history.call_question) == (NOW + timedelta(days=1), None)
        assert (await learners.history(ben)).says_more
        memory = await SqlMemoryRepository(local_sessions).load(mia)
        assert not memory.last_summary
        # Deleted twice: there is none.
        assert not await gone()

    asyncio.run(scenario())
    left = {r["id"]: (r["summary"], r["notes_for_next_time"]) for r in raw_db.rows(
        "select id, summary, notes_for_next_time from public.tutor_sessions "
        "where mode = 'free' and learner_id = any($1)", list(two))}
    assert left == {before[0]: ("", SPOKE), before[1]: ("", ""), before[2]: (None, None),
                    his: ("They move to Leipzig on Saturday.", f"Ask how the move went. {SPOKE}")}
    assert raw_db.rows("select end_reason, ended_at from public.tutor_sessions "
                       "where mode = 'text' and learner_id = $1", mia) == [
        {"end_reason": "idle", "ended_at": NOW + timedelta(seconds=2)}]


def test_moving_an_appointment_ends_and_forgets_nothing(raw_db, local_sessions, two):
    """His lines have the new day with the next message (`Extra.private`)."""
    mia, _ = two
    theirs, chats = SqlAppointments(local_sessions), SqlChats(local_sessions)
    talked(raw_db, mia, timedelta(days=1))

    async def scenario() -> None:
        for days in (2, 3):
            fact = new_fact("appointment", "Termin beim Arzt", NOW, ours=True,
                            happens_at=NOW + timedelta(days=days))
            assert await theirs.put(mia, Appointment(ITS_ID, "arzt", fact), NOW)
            if days == 2:
                await write(chats, mia, Talk(uuid4(), f"{NICO.opening} You write."), "Hallo!",
                            NOW)
        assert await chats.open(mia) is not None
        assert (await SqlLearnerRepository(local_sessions).history(mia)).says_more

    asyncio.run(scenario())


@pytest.mark.parametrize("began, noted", [(timedelta(minutes=5), False),
                                          (timedelta(minutes=-5), True)])
def test_a_talk_that_had_begun_leaves_nothing_of_it(raw_db, local_sessions, two, began, noted):
    """Its review comes later: it would bring back what they deleted meanwhile."""
    mia, _ = two
    facts, memories = SqlFacts(local_sessions), SqlMemoryRepository(local_sessions)
    now = datetime.now(UTC)
    talk = talked(raw_db, mia, NOW - (now - began), analysis_status="pending", summary=None,
                  notes_for_next_time=None)
    old = new_fact("plan", "Zieht nach Leipzig um", now, happens_at=now + timedelta(days=2))
    new = new_fact("plan", "Zieht nach Leipzig um", now, happens_at=now + timedelta(days=3))

    async def scenario() -> None:
        await facts.learn(mia, [old])
        assert await facts.delete(mia, old.id)
        claim = await memories.claim(talk)
        result = ReviewResult("They move to Leipzig.", f"Ask about the move. {SPOKE}",
                              title_de="Ein Umzug")
        assert await memories.apply_review(talk, mia, result, now, claim.attempts,
                                           None)
        await facts.learn(mia, [new], since=now - began)
        assert [f.id for f in await facts.of(mia, now)] == ([new.id] if noted else [])

    asyncio.run(scenario())
    kept = raw_db.row("select summary, notes_for_next_time, title_de, analysis_status "
                      "from public.tutor_sessions where id = $1", talk)
    assert kept == {
        "summary": "They move to Leipzig." if noted else "",
        "notes_for_next_time": f"Ask about the move. {SPOKE}" if noted else SPOKE,
        # (What it was about stays in their notebook.)
        "title_de": "Ein Umzug", "analysis_status": "done"}


def test_an_edit_of_the_profile_keeps_when_they_deleted(raw_db, local_sessions, two):
    mia, _ = two
    facts, learners = SqlFacts(local_sessions), SqlLearnerRepository(local_sessions)
    old, new = likes("Kocht gern"), likes("Backt gern")

    async def scenario() -> None:
        await facts.learn(mia, [old])
        await facts.delete(mia, old.id)
        await learners.update(mia, LearnerPatch(display_name="Mia"))
        await facts.learn(mia, [new], since=NOW - timedelta(minutes=5))
        assert await facts.of(mia, NOW) == []

    asyncio.run(scenario())


@pytest.mark.parametrize("deleted", [None, timedelta(days=2)])
def test_he_is_never_quoted_from_a_rehearsal_nor_from_before_a_deletion(
        raw_db, local_sessions, two, deleted):
    """Their mistakes' examples, the newest words, the sentence they said again: all of it
    stays in the notebook, and none of it goes into his next prompt."""
    mia, _ = two
    old = talked(raw_db, mia, timedelta(days=3))
    practised = talked(raw_db, mia, timedelta(days=1), mode="mission",
                       mission_result=json.dumps({"used": [], "appointment": str(uuid4())}))
    new = talked(raw_db, mia, timedelta(hours=1))
    raw_db.exec("insert into public.learner_mistakes (learner_id, pattern_key, category, "
                "occurrences, sessions_seen, last_seen_at, examples) values "
                "($1, 'plural.noun', 'plural', 3, 3, $2, $3)", mia, NOW, json.dumps([
                    {"said": f"said in {name}", "correct": f"right in {name}",
                     "session_id": str(i), "at": NOW.isoformat()}
                    for name, i in (("old", old), ("new", new), ("practised", practised))]))
    for lemma, i in (("Umzug", old), ("Rezept", practised), ("Suppe", new), ("Garten", None)):
        raw_db.exec("insert into public.learner_words (learner_id, lemma, lemma_key, source, "
                    "first_session_id) values ($1, $2, lower($2), 'taught', $3)", mia, lemma, i)
    for ord, (sentence, i) in enumerate((("Ich brauche ein Rezept.", practised),
                                         ("Ich ziehe um.", old))):
        raw_db.exec("insert into public.session_sentences (session_id, learner_id, ord, "
                    "pattern_key, said, sentence, practised_at) values "
                    "($1, $2, 0, 'plural.noun', 'x', $3, $4)", i, mia, sentence,
                    NOW - timedelta(minutes=ord))
    if deleted is not None:
        raw_db.exec("update public.learners set edited_at = jsonb_build_object('facts', $2::text) "
                    "where id = $1", mia, (NOW - deleted).isoformat())
    memory = asyncio.run(SqlMemoryRepository(local_sessions).load(mia))
    [pattern] = memory.patterns
    before = deleted is None
    assert [e.said for e in pattern.examples] == ["said in old"] * before + ["said in new"]
    assert {w.lemma for w in memory.words} == {"Suppe", "Garten"} | ({"Umzug"} if before else set())
    assert memory.say_again == ("Ich ziehe um." if before else None)
    # How much they have learned hasn't changed.
    assert (memory.word_count, memory.sessions, pattern.occurrences) == (4, 3, 3)
