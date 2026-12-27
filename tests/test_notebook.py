"""The notebook's routes (NOTEBOOK_HANDOFF.md, Part 2) against the in-memory
repository: what a learner sees of what Nico's Brain wrote, and nothing of
anyone else's."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.learners.schemas import CefrLevel, Learner
from app.notebook import rules
from app.notebook.repository import SessionRow
from tests.conftest import bearer, make_token

NOW = datetime.now(UTC)
DAY = timedelta(days=1)


def learner(learners, level: str = "A2") -> tuple[UUID, dict[str, str]]:
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level=CefrLevel(level))
    return sub, bearer(make_token(sub))


def talk(notebook, who: UUID, started: datetime, **kw) -> UUID:
    """A finished, reviewed conversation unless told otherwise."""
    kw.setdefault("ended_at", started + timedelta(minutes=10))
    kw.setdefault("status", "done")
    return notebook.add_session(who, started, **kw)


# ---- Overview ---------------------------------------------------------------------

def test_overview_counts_only_real_conversations(client, learners, notebook):
    mia, h = learner(learners)
    talk(notebook, mia, NOW - 2 * DAY, billed_seconds=767)  # OpenAI's own count
    talk(notebook, mia, NOW - DAY, billed_seconds=None,
         ended_at=NOW - DAY + timedelta(minutes=5))
    # A connection that failed: Nico greeted, the learner never spoke.
    notebook.add_session(mia, NOW - DAY / 2, ended_at=NOW - DAY / 2, status="skipped",
                         turns=(("tutor", "Hallo!"),))
    other, _ = learner(learners)
    talk(notebook, other, NOW - DAY, billed_seconds=6000)

    r = client.get("/v1/notebook", headers=h)
    assert r.status_code == 200, r.text
    stats = r.json()["stats"]
    assert stats["conversations"] == 2
    assert stats["minutes"] == 15  # both from their start to their end
    assert sorted(c["minutes"] for c in client.get(
        "/v1/notebook/conversations", headers=h).json()["items"]) == [5, 10]


@pytest.mark.parametrize(("level", "help_"), [("A0", True), ("A1", True), ("A2", False),
                                             ("B1", False), ("C2", False)])
def test_help_is_on_for_a0_and_a1_only(client, learners, level, help_):
    _, h = learner(learners, level)
    body = client.get("/v1/notebook", headers=h).json()
    assert body["help"] is help_ and body["level"] == level
    assert body["name"] == "Mia"


def test_reviewing_ignores_sessions_that_never_ended(client, learners, notebook):
    mia, h = learner(learners)
    # Live now, or its server died: pending without an end. Never polled for.
    talk(notebook, mia, NOW - timedelta(minutes=5), ended_at=None, status="pending")
    talk(notebook, mia, NOW - timedelta(hours=2), ended_at=NOW - timedelta(minutes=30),
         status="running")  # ended long ago: the sweep's business, not the app's
    assert client.get("/v1/notebook", headers=h).json()["reviewing"] is False

    sid = talk(notebook, mia, NOW - timedelta(minutes=12),
               ended_at=NOW - timedelta(minutes=2), status="pending")
    body = client.get("/v1/notebook", headers=h).json()
    assert body["reviewing"] is True
    notebook.set_session(sid, status="done")
    assert client.get("/v1/notebook", headers=h).json()["reviewing"] is False


def test_a_call_that_just_ended_counts_as_reviewing(client, learners, notebook):
    """The route writes ended_at only once the brain has stopped, a few
    seconds after the call: a session with no end whose last turn is fresh
    has just ended. One whose turns stopped long ago (a dead server) hasn't."""
    mia, h = learner(learners)
    sid = talk(notebook, mia, NOW - timedelta(minutes=9), ended_at=None, status="pending",
               last_turn_at=NOW - timedelta(seconds=4))
    body = client.get("/v1/notebook", headers=h).json()
    assert body["reviewing"] is True and body["latest"]["status"] == "reviewing"
    notebook.set_session(sid, last_turn_at=NOW - timedelta(minutes=3))
    assert client.get("/v1/notebook", headers=h).json()["reviewing"] is False


def test_latest_shows_its_recap_only_once_reviewed(client, learners, notebook):
    mia, h = learner(learners)
    sid = talk(notebook, mia, NOW - timedelta(minutes=20), status="running",
               ended_at=NOW - timedelta(minutes=3), recap_de="Wir haben geplaudert.",
               recap_en="We chatted.")
    latest = client.get("/v1/notebook", headers=h).json()["latest"]
    assert latest["id"] == str(sid) and latest["status"] == "reviewing"
    assert latest["recap_de"] is None and latest["recap_en"] is None
    notebook.set_session(sid, status="done")
    latest = client.get("/v1/notebook", headers=h).json()["latest"]
    assert latest["recap_de"] == "Wir haben geplaudert." and latest["recap_en"] == "We chatted."
    assert latest["minutes"] == 17


def test_a_title_comes_with_the_recap(client, learners, notebook):
    mia, h = learner(learners)
    old = talk(notebook, mia, NOW - 2 * DAY, turns=(("learner", "Ich spiele Schach."),))
    sid = talk(notebook, mia, NOW - timedelta(minutes=20), status="running",
               ended_at=NOW - timedelta(minutes=3), title_de="Schach am Abend",
               title_en="Chess in the evening")

    def shown() -> list[dict]:
        page = client.get("/v1/notebook/conversations", headers=h).json()["items"]
        one = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
        assert page[1]["id"] == str(old)
        # From before there were titles: the field isn't there, and old apps never miss it.
        assert not {"title_de", "title_en"} & set(page[1])
        return [client.get("/v1/notebook", headers=h).json()["latest"], page[0], one]

    assert not any({"title_de", "title_en"} & set(x) for x in shown())
    notebook.set_session(sid, status="done")
    assert [(x["title_de"], x["title_en"]) for x in shown()] == [
        ("Schach am Abend", "Chess in the evening")] * 3
    notebook.forget(sid)
    assert [x["title_de"] for x in shown()] == ["Schach am Abend"] * 3


def test_just_mastered_and_up_next(client, learners, notebook):
    mia, h = learner(learners, "A2")
    started = NOW - timedelta(hours=1)
    talk(notebook, mia, started)
    notebook.add_mistake(mia, "word_order.verb_second", NOW - 10 * DAY, status="resolved",
                         clean_sessions=3, updated_at=NOW - timedelta(minutes=40))
    notebook.add_mistake(mia, "gender.noun", NOW - 2 * DAY, occurrences=2)
    notebook.add_mistake(mia, "case.accusative", NOW - DAY, occurrences=3)
    notebook.add_mistake(mia, "tense.participle", NOW - 60 * DAY, occurrences=6)  # long ago

    body = client.get("/v1/notebook", headers=h).json()
    assert body["just_mastered"] == [{"key": "word_order.verb_second",
                                      "label_de": "Verb an Position 2"}]
    assert body["up_next"] == {"key": "case.accusative", "label_de": "Akkusativ"}
    assert body["stats"] | {"conversations": 0, "minutes": 0} == {
        "conversations": 0, "minutes": 0, "words": 0, "saved": 0,
        "practising": 3, "improving": 0, "mastered": 1}


def test_just_mastered_ignores_patterns_mastered_earlier(client, learners, notebook):
    """Every later clean session writes a resolved pattern again (clean_sessions
    4, 5 … and a new updated_at): it was mastered before, not just now."""
    mia, h = learner(learners, "A2")
    started = NOW - timedelta(hours=1)
    talk(notebook, mia, started)
    notebook.add_mistake(mia, "word_order.verb_second", NOW - 10 * DAY, status="resolved",
                         clean_sessions=4, updated_at=NOW - timedelta(minutes=40))
    notebook.add_mistake(mia, "gender.noun", NOW - 10 * DAY, status="resolved",
                         clean_sessions=3, updated_at=started - DAY)  # an earlier review
    assert client.get("/v1/notebook", headers=h).json()["just_mastered"] == []


def test_just_mastered_waits_for_no_newer_review(client, learners, notebook):
    """A newer conversation still being reviewed (or too short to review)
    doesn't hide what the last finished review resolved."""
    mia, h = learner(learners, "A2")
    reviewed = NOW - timedelta(hours=3)
    talk(notebook, mia, reviewed)
    notebook.add_mistake(mia, "gender.noun", NOW - DAY, status="resolved", clean_sessions=3,
                         updated_at=reviewed + timedelta(minutes=12))
    talk(notebook, mia, NOW - timedelta(minutes=15), status="running",
         ended_at=NOW - timedelta(minutes=1))
    body = client.get("/v1/notebook", headers=h).json()
    assert [m["key"] for m in body["just_mastered"]] == ["gender.noun"]
    assert body["latest"]["status"] == "reviewing"


def test_a_new_learner_has_an_empty_notebook(client, learners):
    _, h = learner(learners)
    body = client.get("/v1/notebook", headers=h).json()
    assert body["latest"] is None and body["up_next"] is None
    assert body["just_mastered"] == [] and body["reviewing"] is False
    assert set(body["stats"].values()) == {0}


# ---- Statuses ---------------------------------------------------------------------

@pytest.mark.parametrize(("status", "attempts", "at", "shown"), [
    ("done", 1, None, "done"),
    ("pending", 0, None, "reviewing"),
    ("pending", 3, None, "none"),  # cut off on its last try, never claimed again
    ("running", 1, None, "reviewing"),
    ("running", 3, timedelta(minutes=-1), "reviewing"),  # its last try, still going
    ("running", 3, timedelta(minutes=-30), "none"),  # died on its last try
    ("failed", 1, None, "reviewing"),  # the sweep tries again
    ("failed", 3, None, "none"),  # given up
    ("skipped", 0, None, "none"),  # too short to review
    (None, 0, None, "none"),  # the brain was off
])
def test_status_none_for_skipped_brain_off_and_given_up(status, attempts, at, shown):
    s = SessionRow(uuid4(), NOW - DAY, NOW - DAY, None, status, attempts,
                   NOW + at if at is not None else None)
    assert rules.status_of(s, NOW) == shown


# ---- Words ------------------------------------------------------------------------

def test_words_page_newest_first_with_cursor(client, learners, notebook):
    mia, h = learner(learners)
    for i, lemma in enumerate(["Apfel", "Brot", "Café", "Dose", "Ei"]):
        notebook.add_word(mia, lemma, NOW - timedelta(hours=10 - i))
    other, _ = learner(learners)
    notebook.add_word(other, "Fremd", NOW)

    seen, cursor = [], None
    for _ in range(4):
        r = client.get("/v1/notebook/words", headers=h,
                       params={"limit": 2} | ({"before": cursor} if cursor else {}))
        assert r.status_code == 200, r.text
        page = r.json()
        seen.append([w["lemma"] for w in page["items"]])
        cursor = page["next"]
        if cursor is None:
            break
    assert seen == [["Ei", "Dose"], ["Café", "Brot"], ["Apfel"]]


def test_saved_means_saved_at(client, learners, notebook):
    """Saving a word Nico had taught keeps it, marked saved: the filter goes
    by when it was saved, whatever its source says."""
    mia, h = learner(learners)
    notebook.add_word(mia, "Termin", NOW - DAY, article="der", gloss="appointment",
                      source="saved", saved_at=NOW - DAY)
    notebook.add_word(mia, "Brötchen", NOW - 2 * DAY, article="das", source="taught",
                      saved_at=NOW - 2 * DAY)
    notebook.add_word(mia, "laufen", NOW - 3 * DAY, pos="verb", source="asked")

    every = client.get("/v1/notebook/words", headers=h).json()["items"]
    assert [(w["lemma"], w["saved"]) for w in every] == [
        ("Termin", True), ("Brötchen", True), ("laufen", False)]
    kept = client.get("/v1/notebook/words", headers=h, params={"saved": True}).json()
    assert [w["lemma"] for w in kept["items"]] == ["Termin", "Brötchen"]
    assert kept["items"][1]["source"] == "taught" and kept["items"][1]["saved_at"]
    stats = client.get("/v1/notebook", headers=h).json()["stats"]
    assert (stats["words"], stats["saved"]) == (3, 2)


def test_new_means_first_met_in_the_latest_conversation(client, learners, notebook):
    mia, h = learner(learners)
    old = talk(notebook, mia, NOW - 3 * DAY)
    latest = talk(notebook, mia, NOW - DAY)
    notebook.add_word(mia, "Hund", NOW - DAY, first_session_id=old)  # met again
    notebook.add_word(mia, "Katze", NOW - DAY, first_session_id=latest)
    items = client.get("/v1/notebook/words", headers=h).json()["items"]
    assert {w["lemma"]: w["new"] for w in items} == {"Hund": False, "Katze": True}
    # A newer conversation still in review: "new" stays with the reviewed one.
    newest = talk(notebook, mia, NOW - timedelta(minutes=20), status="pending",
                  ended_at=NOW - timedelta(minutes=5))
    notebook.add_word(mia, "Maus", NOW - timedelta(minutes=10), first_session_id=newest,
                      source="saved", saved_at=NOW - timedelta(minutes=10))
    items = client.get("/v1/notebook/words", headers=h).json()["items"]
    assert {w["lemma"]: w["new"] for w in items} == {"Maus": False, "Hund": False,
                                                     "Katze": True}


def test_a_word_comes_with_its_conversation_and_a_sentence(client, learners, notebook):
    """The sentence is one that was said in it, without a mistake; once the wording is
    forgotten, or if there is no conversation, there is none."""
    mia, h = learner(learners, "A1")
    lines = [("tutor", "„Oven“ heißt auf Deutsch „Ofen“."),
             ("learner", "Der Brot ist im Ofen."), ("tutor", "Genau, das Brot ist im Ofen."),
             ("learner", "Ich habe einen Garten.")]
    sid = talk(notebook, mia, NOW - DAY, title_de="Brot und Garten", turns=tuple(lines),
               clean_lines=[{"seqs": [i], "speaker": who, "text": text}
                            for i, (who, text) in enumerate(lines)])
    notebook.add_finding(sid, 1, "word", lemma="Ofen", pos="noun", source="asked")
    notebook.add_finding(sid, 1, "mistake", "case.gender", confidence=0.9,
                         said="Der Brot", correct="Das Brot")
    notebook.add_word(mia, "Ofen", NOW - DAY, article="der", first_session_id=sid)
    notebook.add_word(mia, "Regen", NOW - DAY * 2, article="der", first_session_id=sid)
    notebook.add_word(mia, "Tüte", NOW - DAY * 3, article="die", source="topic")
    # Kept in a session in which they never said a word: nothing to open.
    silent = talk(notebook, mia, NOW - DAY * 4, turns=(("tutor", "Hallo!"),))
    notebook.add_word(mia, "Hallo", NOW - DAY * 4, first_session_id=silent)

    def words() -> dict[str, tuple]:
        items = client.get("/v1/notebook/words", headers=h).json()["items"]
        return {w["lemma"]: tuple(w.get(k) for k in ("talk_id", "talk_title", "sentence"))
                for w in items}

    assert words() == {
        "Ofen": (str(sid), "Brot und Garten", "Das Brot ist im Ofen."),
        "Regen": (str(sid), "Brot und Garten", None),
        "Tüte": (None, None, None), "Hallo": (None, None, None)}
    notebook.forget(sid)
    assert words()["Ofen"] == (str(sid), "Brot und Garten", None)


# ---- Practice ---------------------------------------------------------------------

def test_practice_groups_order_and_level_filter(client, learners, notebook):
    mia, h = learner(learners, "A1")
    ex = ({"said": "ich habe gegeht", "correct": "ich bin gegangen", "session_id": "x",
           "at": "2026-12-01T10:00:00+00:00"},
          {"said": "ich habe gefahrt", "correct": "ich bin gefahren", "session_id": "y",
           "at": "2026-12-08T10:00:00+00:00"})
    notebook.add_mistake(mia, "tense.perfekt_auxiliary", NOW - DAY, occurrences=5,
                         sessions_seen=2, examples=ex)
    notebook.add_mistake(mia, "gender.noun", NOW - 30 * DAY, occurrences=8)  # faded
    notebook.add_mistake(mia, "word_order.verb_final", NOW, occurrences=9)  # A2: hidden
    notebook.add_mistake(mia, "conjugation.ending", NOW - 3 * DAY, status="improving",
                         clean_sessions=1)
    notebook.add_mistake(mia, "separable.prefix", NOW - DAY, status="improving",
                         clean_sessions=2)
    notebook.add_mistake(mia, "case.accusative", NOW - 9 * DAY, status="resolved",
                         clean_sessions=3, updated_at=NOW - 5 * DAY)
    notebook.add_mistake(mia, "plural.noun", NOW - 9 * DAY, status="resolved",
                         clean_sessions=5, updated_at=NOW - DAY)

    body = client.get("/v1/notebook/practice", headers=h).json()
    assert [p["key"] for p in body["practising"]] == ["tense.perfekt_auxiliary", "gender.noun"]
    assert [p["key"] for p in body["improving"]] == ["separable.prefix", "conjugation.ending"]
    assert [p["key"] for p in body["mastered"]] == ["plural.noun", "case.accusative"]
    first = body["practising"][0]
    assert first["label_de"] == "Perfekt: sein oder haben?"
    assert first["description_de"].startswith("Bewegung und Veränderung")
    assert first["description_en"].startswith("Perfekt with 'sein'")
    assert first["examples"] == [  # newest first, without where and when
        {"said": "ich habe gefahrt", "correct": "ich bin gefahren"},
        {"said": "ich habe gegeht", "correct": "ich bin gegangen"}]


def test_other_misc_is_never_shown(client, learners, notebook):
    mia, h = learner(learners, "C2")
    talk(notebook, mia, NOW - DAY)
    notebook.add_mistake(mia, "other.misc", NOW, occurrences=50)
    notebook.add_mistake(mia, "other.misc_unknown", NOW, occurrences=50)  # not in the catalog
    body = client.get("/v1/notebook/practice", headers=h).json()
    assert body == {"practising": [], "improving": [], "mastered": []}
    assert client.get("/v1/notebook", headers=h).json()["up_next"] is None


def test_a0_sees_no_practice_cards(client, learners, notebook):
    mia, h = learner(learners, "A0")
    notebook.add_mistake(mia, "word_order.verb_second", NOW, occurrences=4)
    notebook.add_mistake(mia, "gender.noun", NOW, status="resolved", clean_sessions=3)
    body = client.get("/v1/notebook/practice", headers=h).json()
    assert body == {"practising": [], "improving": [], "mastered": []}
    stats = client.get("/v1/notebook", headers=h).json()["stats"]
    assert (stats["practising"], stats["improving"], stats["mastered"]) == (0, 0, 0)


# ---- Conversations ----------------------------------------------------------------

def test_conversations_page_counts_only_sure_reviewed_corrections(client, learners, notebook):
    mia, h = learner(learners, "A1")
    turns = (("tutor", "Was hast du gestern gemacht?"),
             ("learner", "Gestern ich habe Fußball gespielt."),
             ("tutor", "Ah, gestern hast du Fußball gespielt!"))
    done = talk(notebook, mia, NOW - DAY, turns=turns, recap_de="Wir sprachen über Fußball.")
    for key, confidence, rejected in [
        ("word_order.verb_second", 0.9, False),  # counts
        ("gender.noun", 0.5, False),  # unsure
        ("case.accusative", 0.95, True),  # the review rejected it
        ("other.misc", 0.99, False),  # counts, though it has no rule
        ("other.misc", 0.99, True),
        ("word_order.verb_final", 0.99, False),  # above A1
    ]:
        notebook.add_finding(done, 1, "mistake", key, confidence=confidence, rejected=rejected,
                             said="Gestern ich habe", correct="Gestern habe ich")
    # Unsure in the call, and the review found that it is one.
    notebook.add_finding(done, 1, "mistake", "tense.participle", confidence=0.7, confirmed=True,
                         said="gespielt", correct="gespielt")
    notebook.add_finding(done, 1, "word", lemma="Fußball", pos="noun", article="der",
                         gloss="football", source="taught")
    notebook.add_finding(done, 1, "word", ord=1, lemma="spielen", pos="verb",
                         source="asked", rejected=True)
    pending = talk(notebook, mia, NOW - timedelta(minutes=30), status="pending",
                   turns=turns, ended_at=NOW - timedelta(minutes=5))
    notebook.add_finding(pending, 1, "mistake", "word_order.verb_second", confidence=0.9,
                         said="Gestern ich habe", correct="Gestern habe ich")

    items = client.get("/v1/notebook/conversations", headers=h).json()["items"]
    assert [(i["status"], i["corrections"], i["words"]) for i in items] == [
        ("reviewing", 0, 0), ("done", 3, 1)]
    assert items[1]["recap_de"] == "Wir sprachen über Fußball." and items[1]["minutes"] == 10


def test_conversations_page_by_page(client, learners, notebook):
    mia, h = learner(learners)
    ids = [talk(notebook, mia, NOW - timedelta(days=d)) for d in range(5)]
    first = client.get("/v1/notebook/conversations", headers=h, params={"limit": 3}).json()
    assert [i["id"] for i in first["items"]] == [str(i) for i in ids[:3]]
    rest = client.get("/v1/notebook/conversations", headers=h,
                      params={"limit": 3, "before": first["next"]}).json()
    assert [i["id"] for i in rest["items"]] == [str(i) for i in ids[3:]]
    assert rest["next"] is None


@pytest.mark.parametrize("path", ["/v1/notebook/words", "/v1/notebook/conversations"])
@pytest.mark.parametrize("cursor", ["nonsense", "", "MjAyNi0xMi0wOQ", "!!!",
                                    rules.encode_cursor(datetime(2026, 12, 9), 3)])
def test_bad_cursor_is_422(client, learners, path, cursor):
    _, h = learner(learners)
    assert client.get(path, headers=h, params={"before": cursor}).status_code == 422


@pytest.mark.parametrize("path", [
    "/v1/notebook", "/v1/notebook/words", "/v1/notebook/practice",
    "/v1/notebook/conversations", f"/v1/notebook/conversations/{uuid4()}"])
def test_no_token_is_401(client, path):
    assert client.get(path).status_code == 401


# ---- One conversation -------------------------------------------------------------

TURNS = (
    ("tutor", "Was hast du am Wochenende gemacht?"),
    ("learner", "Ich habe nach Berlin gefahrt."),
    ("tutor", "Mhm."),
    ("learner", "Und dann ich habe meine Oma besucht!"),
    ("tutor", "Schön! Du bist nach Berlin gefahren und hast deine Oma besucht."),
)
# As the page shows them: the "Mhm" is gone, and theirs is one line, with the first number.
THEIRS = f"{TURNS[1][1]} {TURNS[3][1]}"


def conversation_with_marks(notebook, mia: UUID, **kw) -> UUID:
    sid = talk(notebook, mia, NOW - DAY, turns=TURNS, **kw)
    notebook.add_finding(sid, 1, "exchange", seqs=[1, 3], seconds=1.2, cost_usd=0.0004,
                         tokens={"input": 900, "cached": 0, "output": 80})
    notebook.add_finding(sid, 1, "mistake", "tense.perfekt_auxiliary", confidence=0.95,
                         said="Ich habe nach Berlin gefahrt", correct="Ich bin nach Berlin "
                         "gefahren", detail="SECRET-DETAIL", tutor_corrected=True)
    notebook.add_finding(sid, 1, "mistake", "word_order.verb_second", ord=1, confidence=0.9,
                         said="Und dann ich habe", correct="Und dann habe ich",
                         tutor_corrected=False)
    notebook.add_finding(sid, 1, "mistake", "tense.participle", ord=2, confidence=0.9,
                         said="ich bin gefahrt worden", correct="gefahren")  # not in the line
    notebook.add_finding(sid, 1, "word", lemma="Oma", pos="noun", article="die",
                         gloss="grandma", source="asked")
    return sid


def test_marks_sit_where_the_words_were_said(client, learners, notebook):
    mia, h = learner(learners, "A2")
    sid = conversation_with_marks(notebook, mia)
    r = client.get(f"/v1/notebook/conversations/{sid}", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(t["seq"], t["text"]) for t in body["turns"]] == [
        (0, TURNS[0][1]), (1, THEIRS), (4, TURNS[4][1])]
    first, second, lost = body["marks"]
    assert (first["turn_seq"], THEIRS[first["start"]:first["end"]]) == (
        1, "Ich habe nach Berlin gefahrt")
    assert first["tutor_corrected"] is True and first["label_de"] == "Perfekt: sein oder haben?"
    # Said after Nico's "Mhm": in the exchange's second line, which is one with the first.
    assert (second["turn_seq"], THEIRS[second["start"]:second["end"]]) == (
        1, "Und dann ich habe")
    assert (lost["turn_seq"], lost["start"], lost["end"]) == (1, None, None)
    assert body["words"] == [{"lemma": "Oma", "article": "die", "gloss": "grandma",
                              "source": "asked", "turn_seq": 1}]


def test_a_conversation_whose_wording_is_forgotten_keeps_what_was_learnt(
        client, learners, notebook):
    """KEEP_TRANSCRIPTS_DAYS: only the lines go. It still counts, with its
    recap, its corrections (each on its own) and its words."""
    mia, h = learner(learners, "A2")
    sid = conversation_with_marks(notebook, mia)
    path = f"/v1/notebook/conversations/{sid}"
    before, all_before = client.get(path, headers=h).json(), client.get(
        "/v1/notebook", headers=h).json()
    notebook.forget(sid)
    after = client.get(path, headers=h).json()
    assert after["turns"] == []
    assert [(m["said"], m["correct"]) for m in after["marks"]] == [
        (m["said"], m["correct"]) for m in before["marks"]]
    assert {(m["start"], m["end"]) for m in after["marks"]} == {(None, None)}
    for same in ("words", "recap_de", "recap_en", "minutes", "status"):
        assert after[same] == before[same]
    assert client.get("/v1/notebook", headers=h).json() == all_before


def test_internal_fields_never_leave(client, learners, notebook):
    mia, h = learner(learners, "A2")
    sid = conversation_with_marks(notebook, mia)
    notebook.add_mistake(mia, "gender.noun", NOW, examples=(
        {"said": "der Lampe", "correct": "die Lampe", "session_id": str(sid),
         "at": NOW.isoformat()},))
    texts = [client.get(path, headers=h).text for path in (
        "/v1/notebook", "/v1/notebook/words", "/v1/notebook/practice",
        "/v1/notebook/conversations", f"/v1/notebook/conversations/{sid}")]
    for text in texts:
        for leak in ("SECRET-DETAIL", "cost_usd", "tokens", "seconds", "instructions",
                     "summary", "notes", "model", "voice", "upstream", "session_id",
                     "confidence", "rejected", "payload"):
            assert leak not in text, (leak, text)


def test_another_learners_conversation_is_404(client, learners, notebook):
    mia, _ = learner(learners)
    sid = conversation_with_marks(notebook, mia)
    _, other = learner(learners)
    r = client.get(f"/v1/notebook/conversations/{sid}", headers=other)
    assert r.status_code == 404
    unknown = client.get(f"/v1/notebook/conversations/{uuid4()}", headers=other)
    assert r.json() == unknown.json()


def test_unknown_id_is_404(client, learners):
    _, h = learner(learners)
    assert client.get(f"/v1/notebook/conversations/{uuid4()}", headers=h).status_code == 404
    assert client.get("/v1/notebook/conversations/not-a-uuid", headers=h).status_code == 422


def test_a_session_without_the_learner_is_not_a_conversation(client, learners, notebook):
    mia, h = learner(learners)
    sid = notebook.add_session(mia, NOW - DAY, ended_at=NOW - DAY, status="skipped",
                               turns=(("tutor", "Hallo!"),))
    assert client.get(f"/v1/notebook/conversations/{sid}", headers=h).status_code == 404
    assert client.get("/v1/notebook/conversations", headers=h).json()["items"] == []


def test_marks_only_after_review(client, learners, notebook):
    mia, h = learner(learners, "A2")
    sid = conversation_with_marks(notebook, mia, status="running",
                                  ended_at=NOW - timedelta(minutes=1))
    body = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
    assert body["status"] == "reviewing"
    assert body["marks"] == [] and body["words"] == [] and body["recap_de"] is None
    assert len(body["turns"]) == 3  # the transcript shows at once
    notebook.set_session(sid, status="done")
    assert len(client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"]) == 3


def test_rejected_and_unsure_findings_are_never_marked(client, learners, notebook):
    mia, h = learner(learners, "B2")
    sid = talk(notebook, mia, NOW - DAY, turns=TURNS)
    notebook.add_finding(sid, 1, "mistake", "tense.participle", confidence=0.79,
                         said="gefahrt", correct="gefahren")
    notebook.add_finding(sid, 1, "mistake", "tense.perfekt_auxiliary", ord=1, confidence=0.99,
                         rejected=True, said="Ich habe", correct="Ich bin")
    notebook.add_finding(sid, 1, "mistake", "other.misc", ord=2, confidence=0.79,
                         said="nach Berlin", correct="nach Berlin")
    notebook.add_finding(sid, 1, "mistake", None, ord=3, confidence=0.99,
                         said="nach", correct="nach")
    assert client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"] == []


def test_a_mistake_without_a_rule_is_shown_in_its_conversation_alone(client, learners, notebook):
    """"Ich bin 31 Jahre": found, sure, and never shown, for the catalogue has no rule
    for it. It has a neutral name, and nothing to practise comes of it."""
    mia, h = learner(learners, "A1")
    line = "Ich bin zwanzig Jahre."
    sid = talk(notebook, mia, NOW - DAY, turns=(("tutor", "Wie alt bist du?"), ("learner", line)))
    notebook.add_finding(sid, 1, "mistake", "other.misc", confidence=0.85,
                         said="Ich bin zwanzig Jahre", correct="Ich bin zwanzig Jahre alt")
    notebook.add_mistake(mia, "other.misc", NOW)
    [mark] = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"]
    assert (mark["turn_seq"], line[mark["start"]:mark["end"]]) == (1, "Ich bin zwanzig Jahre")
    assert mark["correct"] == "Ich bin zwanzig Jahre alt"
    assert mark["label_de"] == "Kleine Korrektur" and mark["description_de"]
    assert "mistake" not in mark["description_en"].lower()
    practice = client.get("/v1/notebook/practice", headers=h).json()
    assert practice == {"practising": [], "improving": [], "mastered": []}


def test_an_unsure_mistake_is_shown_once_the_review_has_confirmed_it(client, learners, notebook):
    """"Ich finde Wort im Notizbuch", 0.78 sure."""
    mia, h = learner(learners, "A1")
    sid = talk(notebook, mia, NOW - DAY,
               turns=(("tutor", "Und?"), ("learner", "Ich finde Wort im Buch.")))
    for i, more in enumerate(({"confirmed": True}, {}, {"confirmed": True, "rejected": True})):
        notebook.add_finding(sid, 1, "mistake", "article.missing_or_extra", ord=i,
                             confidence=0.78, said="Wort", correct=f"das Wort {i}", **more)
    marks = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"]
    assert [m["correct"] for m in marks] == ["das Wort 0"]


def test_marks_follow_the_level_filter(client, learners, notebook):
    mia, h = learner(learners, "A1")
    sid = talk(notebook, mia, NOW - DAY, turns=TURNS)
    notebook.add_finding(sid, 3, "mistake", "word_order.verb_final", confidence=0.95,
                         said="Und dann ich habe", correct="Und dann habe ich")  # A2
    notebook.add_finding(sid, 3, "mistake", "word_order.verb_second", ord=1, confidence=0.95,
                         said="Und dann ich habe", correct="Und dann habe ich")  # A1
    marks = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"]
    assert [m["key"] for m in marks] == ["word_order.verb_second"]
    assert THEIRS[marks[0]["start"]:marks[0]["end"]] == "Und dann ich habe"  # no exchange row


@pytest.mark.parametrize(("between", "marked"), [
    ("Mhm.", "Berlin gefahrt. Und dann"), ("Wirklich?", "Berlin gefahrt")])
def test_a_correction_running_on_is_marked_from_where_it_starts(client, learners, notebook,
                                                                between, marked):
    """Past a "Mhm", which the page leaves out, or past a line that stays."""
    mia, h = learner(learners, "A2")
    sid = talk(notebook, mia, NOW - DAY, turns=(*TURNS[:2], ("tutor", between), *TURNS[3:]))
    notebook.add_finding(sid, 1, "exchange", seqs=[1, 3])
    notebook.add_finding(sid, 1, "mistake", "tense.participle", confidence=0.9,
                         said="Berlin gefahrt Und dann", correct="Berlin gefahren")
    body = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
    line, [mark] = body["turns"][1]["text"], body["marks"]
    assert (mark["turn_seq"], line[mark["start"]:mark["end"]]) == (1, marked)


# Two at once, as `session_turns` keeps it: every change of voice is a line.
AT_ONCE = (
    ("tutor", "Magst du Musik? Bogdan, bist du noch da?"),
    ("learner", "Ja, ich bin noch da. Ich höre gern Musik und spiele mit"),
    ("tutor", "Ja,"),
    ("learner", "mein Bruder Gitarre"),
    ("tutor", "schön. Einen Moment, ich schaue kurz in meine Notizen."),
    ("learner", "Was"),
    ("tutor", "Ihr spielt zusammen"),
    ("learner", "heißt „zusammen"),
    ("tutor", "."),
)


def test_a_call_reads_like_a_dialogue(client, learners, notebook):
    """And every correction stands where its words are now."""
    mia, h = learner(learners, "A2")
    sid = talk(notebook, mia, NOW - DAY, turns=AT_ONCE)
    notebook.add_finding(sid, 1, "exchange", seqs=[1, 3])
    notebook.add_finding(sid, 1, "mistake", "case.dative_preposition", confidence=0.9,
                         said="mit mein Bruder", correct="mit meinem Bruder")
    notebook.add_finding(sid, 5, "exchange", seqs=[5, 7])
    notebook.add_finding(sid, 5, "word", lemma="zusammen", pos="adv", source="asked")
    body = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
    assert [(t["seq"], t["speaker"], t["text"]) for t in body["turns"]] == [
        (0, "tutor", "Magst du Musik?"),
        (1, "learner", "Ich höre gern Musik und spiele mit mein Bruder Gitarre."),
        (2, "tutor", "Ja, schön."), (5, "learner", "Was heißt „zusammen“?"),
        (6, "tutor", "Ihr spielt zusammen.")]
    [mark], [word] = body["marks"], body["words"]
    line = body["turns"][1]["text"]
    assert (mark["turn_seq"], line[mark["start"]:mark["end"]]) == (1, "mit mein Bruder")
    assert (word["lemma"], word["turn_seq"]) == ("zusammen", 5)


def test_the_version_written_after_the_call_is_the_one_that_is_shown(client, learners, notebook):
    """With the corrections in it, and gone with the words when they are forgotten."""
    mia, h = learner(learners, "A2")
    sid = talk(notebook, mia, NOW - DAY, turns=AT_ONCE, clean_lines=[
        {"seqs": [0], "speaker": "tutor", "text": "Magst du Musik?"},
        {"seqs": [1, 3], "speaker": "learner",
         "text": "Ich höre gern Musik, und spiele mit mein Bruder Gitarre."},
        {"seqs": [5, 7], "speaker": "learner", "text": "Was heißt „zusammen“?"},
        {"seqs": [6], "speaker": "tutor", "text": "Ihr spielt zusammen."}])
    notebook.add_finding(sid, 1, "exchange", seqs=[1, 3])
    notebook.add_finding(sid, 1, "mistake", "case.dative_preposition", confidence=0.9,
                         said="mit mein Bruder", correct="mit meinem Bruder")
    notebook.add_finding(sid, 7, "word", lemma="zusammen", pos="adv", source="asked")
    path = f"/v1/notebook/conversations/{sid}"
    body = client.get(path, headers=h).json()
    assert [(t["seq"], t["text"]) for t in body["turns"]] == [
        (0, "Magst du Musik?"), (1, "Ich höre gern Musik, und spiele mit mein Bruder Gitarre."),
        (5, "Was heißt „zusammen“?"), (6, "Ihr spielt zusammen.")]
    [mark], [word] = body["marks"], body["words"]
    line = body["turns"][1]["text"]
    assert (mark["turn_seq"], line[mark["start"]:mark["end"]]) == (1, "mit mein Bruder")
    assert word["turn_seq"] == 5
    notebook.forget(sid)
    assert client.get(path, headers=h).json()["turns"] == []


def test_a_written_conversation_stands_as_it_was_typed(client, learners, notebook):
    mia, h = learner(learners, "A2")
    lines = (("learner", "hallo"), ("learner", "wie gehts"), ("tutor", "Gut … und dir?"),
             ("learner", "tschüss"), ("tutor", "Tschüss!"), ("learner", "tschüss"))
    sid = talk(notebook, mia, NOW - DAY, turns=lines, written=True)
    body = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
    assert [(t["speaker"], t["text"]) for t in body["turns"]] == list(lines)


def test_a_correction_whose_line_is_gone_hangs_on_the_one_before(client, learners, notebook):
    """Its words were never in it, or the page would have kept them."""
    mia, h = learner(learners, "A2")
    sid = talk(notebook, mia, NOW - DAY, turns=(
        ("learner", "Ich bin müde"), ("tutor", "Warum?"), ("learner", "..."),
        ("tutor", "Kein Problem."), ("learner", "Ich habe viel gearbeitet")))
    for i, seq in enumerate((2, 0)):
        notebook.add_finding(sid, seq, "mistake", "tense.participle", ord=i, confidence=0.9,
                             said="gearbeit", correct="gearbeitet")
    body = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()
    assert [t["seq"] for t in body["turns"]] == [0, 1, 4]
    assert {(m["turn_seq"], m["start"]) for m in body["marks"]} == {(0, None)}


def test_offsets_count_as_the_app_does(client, learners, notebook):
    """Dart strings count UTF-16 units: an emoji before a mark is two."""
    mia, h = learner(learners, "A2")
    line = "😊 Straße, ich habe gegeht"
    sid = talk(notebook, mia, NOW - DAY, turns=(("tutor", "Na?"), ("learner", line)))
    notebook.add_finding(sid, 1, "mistake", "tense.perfekt_auxiliary", confidence=0.9,
                         said="ich habe gegeht", correct="ich bin gegangen")
    mark = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"][0]
    units = line.encode("utf-16-le")
    assert units[2 * mark["start"]:2 * mark["end"]].decode("utf-16-le") == "ich habe gegeht"


def test_the_same_words_twice_get_both_places(client, learners, notebook):
    mia, h = learner(learners, "A2")
    line = "Ich habe gegeht, und dann ich habe gegeht."
    sid = talk(notebook, mia, NOW - DAY, turns=(("tutor", "Und?"), ("learner", line)))
    for i in range(2):
        notebook.add_finding(sid, 1, "mistake", "tense.perfekt_auxiliary", ord=i,
                             confidence=0.9, said="ich habe gegeht",
                             correct="ich bin gegangen")
    marks = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["marks"]
    assert [(m["start"], m["end"]) for m in marks] == [(0, 15), (26, 41)]


def test_overlapping_marks_keep_the_first_in_place(client, learners, notebook):
    mia, h = learner(learners, "B1")
    sid = talk(notebook, mia, NOW - DAY, turns=TURNS)
    notebook.add_finding(sid, 1, "mistake", "tense.perfekt_auxiliary", confidence=0.95,
                         said="Ich habe nach Berlin", correct="Ich bin nach Berlin")
    notebook.add_finding(sid, 1, "mistake", "tense.participle", ord=1, confidence=0.95,
                         said="Berlin gefahrt", correct="Berlin gefahren")
    first, second = client.get(f"/v1/notebook/conversations/{sid}",
                               headers=h).json()["marks"]
    assert (first["start"], first["end"]) == (0, 20)
    assert (second["start"], second["end"]) == (None, None)


def test_words_of_a_conversation_include_saved_ones(client, learners, notebook):
    mia, h = learner(learners)
    start = NOW - DAY
    sid = talk(notebook, mia, start, turns=TURNS)
    notebook.add_finding(sid, 1, "word", lemma="Oma", pos="noun", article="die",
                         gloss="grandma", source="taught")
    # Saved in this conversation, new then: first met here.
    notebook.add_word(mia, "Wochenende", start + timedelta(minutes=3), article="das",
                      gloss="weekend", source="saved", saved_at=start + timedelta(minutes=3),
                      first_session_id=sid)
    # Taught here, then saved here too.
    notebook.add_word(mia, "Oma", start + timedelta(minutes=4), article="die",
                      source="saved", saved_at=start + timedelta(minutes=4),
                      first_session_id=sid)
    # Saved in another conversation.
    notebook.add_word(mia, "Zug", NOW - 5 * DAY, article="der", source="saved",
                      saved_at=NOW - 5 * DAY)
    words = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["words"]
    assert [(w["lemma"], w["source"], w["turn_seq"]) for w in words] == [
        ("Oma", "saved", 1), ("Wochenende", "saved", 0)]  # each where it is said
    row = client.get("/v1/notebook/conversations", headers=h).json()["items"][0]
    assert row["words"] == 2


def test_words_saved_during_the_session_are_listed(client, learners, notebook):
    """A word known from an earlier conversation and saved in this one keeps
    its first conversation; it still belongs to this one's words."""
    mia, h = learner(learners)
    earlier = talk(notebook, mia, NOW - 5 * DAY)
    start = NOW - DAY
    sid = talk(notebook, mia, start, turns=TURNS)
    notebook.add_word(mia, "Bahnhof", start + timedelta(minutes=2), article="der",
                      source="saved", saved_at=start + timedelta(minutes=2),
                      first_session_id=earlier, times_seen=2)
    # Saved a minute after the end: the desk still reports a late save.
    notebook.add_word(mia, "Gleis", start + timedelta(minutes=11), article="das",
                      source="saved", saved_at=start + timedelta(minutes=11))
    words = client.get(f"/v1/notebook/conversations/{sid}", headers=h).json()["words"]
    assert [w["lemma"] for w in words] == ["Bahnhof", "Gleis"]
    assert client.get(f"/v1/notebook/conversations/{earlier}", headers=h).json()["words"] == []


def test_no_test_can_reach_the_hosted_database():
    from app.notebook.repository import SqlNotebookRepository

    with pytest.raises(AssertionError, match="SqlNotebookRepository"):
        SqlNotebookRepository(None)  # type: ignore[arg-type]
