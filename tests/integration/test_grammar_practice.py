"""A delivery of the content pipeline, from its folder to what an app is
served, on the local database (`scripts/pieces.py deliver`,
`grammar_practice_live`). These tests commit; each puts back what it
changed."""

import asyncio
import hashlib
import json

import pytest
from sqlalchemy import text

from app.grammar import cards as grammar_cards
from app.grammar.cards import SqlGrammarRepository, served_for
from app.pieces import tools
from app.pieces.catalog import catalog
from app.pieces.service import checker_for
from app.pieces.store import SqlPieceStore
from tests.conftest import settings

ALL = frozenset(t.key for t in catalog().types())
SOURCE = {"url": "https://tatoeba.org/en/sentences/show/1", "title": "Tatoeba, sentence 1",
          "licence": "CC-BY-2.0-FR", "attribution": "CK on Tatoeba (https://tatoeba.org)"}


def run(coroutine):
    return asyncio.run(coroutine)


@pytest.fixture
def store(local_sessions, raw_db):
    if raw_db.val("select to_regclass('public.grammar_practice_live')") is None:
        pytest.skip("the local database has no practice yet: supabase migration up")
    store = SqlPieceStore(local_sessions)
    run(tools.check(store, run(checker_for(settings(), store))))
    yield store
    raw_db.exec("delete from public.pieces where batch like 'test-delivery%'")


def line(n: int, type_: str, data: dict, level="A1", key="case.dative_preposition", **more):
    return json.dumps({"type": type_, "v": 1, "level": level, "external_id": f"test-{n}",
                       "pattern_key": key, "tags": ["practice", "topic:travel"],
                       "lemmas": ["Bus"], "licence": "CC-BY-2.0-FR", "source": [SOURCE],
                       "attribution": "Tatoeba (tatoeba.org): CK", "data": data} | more,
                      ensure_ascii=False)


def gap(noun: str, **more) -> dict:
    return {"sentence": f"Ich fahre mit ___ {noun}.", "options": ["dem", "den", "der"],
            "en": "I'm going by it.", "show": {
                "sign": "link", "words": [{"at": 2, "word": "mit"}, {"at": 3, "word": "d[em]"}],
                "de": "mit + Dativ", "en": "mit takes the dative"}} | more


def sort() -> dict:
    return next(e.data for e in catalog().get("grammar.sort").examples("valid")
                if e.name == "a2_case")


def delivery(folder, files: dict[str, list[str]], retire=()):
    folder.mkdir(exist_ok=True)
    entries = []
    for batch, lines in files.items():
        text = "".join(row + "\n" for row in lines)
        (folder / f"{batch}.jsonl").write_text(text, encoding="utf-8")
        entries.append({"file": f"{batch}.jsonl", "batch": batch, "lines": len(lines),
                        "sha256": hashlib.sha256(text.encode()).hexdigest()})
    (folder / "manifest.json").write_text(json.dumps(
        {"name": "test", "files": entries, "retire": list(retire)}), encoding="utf-8")
    return folder


def deliver(store, folder, **how):
    return run(tools.deliver(store, run(checker_for(settings(), store)), folder, **how))


def live(db) -> list[tuple]:
    return [(r["external_id"], r["level"]) for r in db.rows(
        "select external_id, level::text as level from public.grammar_practice_live "
        "where batch like 'test-delivery%' order by external_id")]


def test_a_delivery_goes_live_only_when_told_to(store, raw_db, tmp_path):
    folder = delivery(tmp_path / "d", {
        "test-delivery-a1": [line(1, "gap", gap("Bus")), line(2, "gap", gap("Zug")),
                             line(3, "gap", gap("Auto", options=["dem", "dem", "der"]))],
        "test-delivery-a2": [line(4, "grammar.sort", sort(), level="A2")]})
    code, said = deliver(store, folder, dry_run=True)
    assert code == 1 and said[-1] == "dry run: nothing written"
    assert "2 new, 0 there already, 0 changed since, 1 refused" in said[1]
    assert "line 3: refused" in said[2]
    assert raw_db.val("select count(*) from public.pieces where batch like 'test-del%'") == 0

    code, said = deliver(store, folder)
    assert code == 1 and "drafts only" in said[-1]
    assert raw_db.val("select count(*) from public.pieces where batch like 'test-del%' "
                      "and status = 'draft'") == 3
    assert live(raw_db) == []

    code, said = deliver(store, folder, publish_too=True)
    assert live(raw_db) == [("test-1", "A1"), ("test-2", "A1"), ("test-4", "A2")]
    assert any("2 there already" in s for s in said)
    # What an app gets, with who wrote it.
    async def cards():
        return await SqlGrammarRepository(store._sessions).cards()

    body = served_for(run(cards()), ALL, 2)
    card = next(c for c in body["cards"] if c["key"] == "case.dative_preposition")
    mine = [p for p in card["practice"] if "Ich fahre mit" in json.dumps(p) or
            p["type"] == "grammar.sort"]
    assert [p["type"] for p in mine] == ["gap", "gap", "grammar.sort"]
    assert mine[0]["show"]["words"][1] == {"at": 3, "word": "d[em]"}
    assert mine[0]["source"]["attribution"] == "Tatoeba (tatoeba.org): CK"
    # Once more: nothing twice.
    deliver(store, folder, publish_too=True)
    assert len(live(raw_db)) == 3


def test_a_database_without_the_view_yet_serves_the_cards(store, monkeypatch):
    """A push deploys the backend at once, its migrations go in by hand: until
    then every app gets its cards, and the start-up call its versions."""
    monkeypatch.setattr(grammar_cards, "practice_there_statement",
                        lambda: text("select to_regclass('public.not_there') is not null"))
    monkeypatch.setattr(grammar_cards, "live_practice_statement",
                        lambda: text("select * from public.not_there"))
    live = run(SqlGrammarRepository(store._sessions).cards())
    assert len(live) == len(grammar_cards.repo_live_cards())
    assert all(c.practice == () for c in live)
    # (A card after A2 only for who has its course: tests/test_course_after_a2.py.)
    assert len(served_for(live, ALL, 1)["cards"]) == sum(c.card.level.value <= "A2" for c in live)
    assert all(c["practice"] == [] for c in served_for(live, ALL, 2)["cards"])


def test_new_content_of_a_delivered_piece_waits_to_be_asked_for(store, raw_db, tmp_path):
    deliver(store, delivery(tmp_path / "d", {
        "test-delivery-a1": [line(1, "gap", gap("Bus"))]}), publish_too=True)
    changed = delivery(tmp_path / "e", {
        "test-delivery-a1": [line(1, "gap", gap("Bus", en="I'm taking the bus."))]})
    _, said = deliver(store, changed, publish_too=True)
    assert any("1 changed since" in s for s in said) and any("--update" in s for s in said)

    def english():
        return raw_db.val("select data ->> 'en' from public.pieces where external_id = 'test-1' "
                          "and batch like 'test-del%'")

    assert english() == "I'm going by it."
    deliver(store, changed, publish_too=True, update=True)
    assert english() == "I'm taking the bus."
    # A new revision of the same piece, live again at once.
    assert raw_db.val("select rev from public.pieces where external_id = 'test-1'") == 2
    assert live(raw_db) == [("test-1", "A1")]


def test_what_was_rejected_since_is_retired(store, raw_db, tmp_path):
    deliver(store, delivery(tmp_path / "d", {"test-delivery-a1": [
        line(1, "gap", gap("Bus")), line(2, "gap", gap("Zug"))]}), publish_too=True)
    _, said = deliver(store, delivery(tmp_path / "e", {
        "test-delivery-a1": [line(1, "gap", gap("Bus"))]}, retire=["test-2"]),
        publish_too=True)
    assert "  retired 1 that were rejected since" in said
    assert live(raw_db) == [("test-1", "A1")]


def test_only_practice_is_practice(store, raw_db, tmp_path):
    deliver(store, delivery(tmp_path / "d", {"test-delivery-a1": [
        line(1, "gap", gap("Bus")),
        line(2, "gap", gap("Zug"), tags=["topic:travel"]),
        line(3, "gap", gap("Auto"), pattern_key=None),
        line(4, "gap", gap("Rad"), level="B2")]}), publish_too=True)
    assert live(raw_db) == [("test-1", "A1")]
    # Taken off by hand, as in the dashboard.
    raw_db.exec("update public.pieces set status = 'retired' where external_id = 'test-1'")
    assert live(raw_db) == []


def test_wohin_oder_wo_is_practice_of_its_card(store, raw_db, tmp_path):
    """`grammar.place` (2026-12-23) is in the view's list of types, and an app
    that doesn't draw it gets its card without it."""
    place = next(e.data for e in catalog().get("grammar.place").examples("valid")
                 if e.name == "a2_mouse_under_table")
    key = "case.two_way_preposition"
    deliver(store, delivery(tmp_path / "d", {"test-delivery-a2": [
        line(1, "grammar.place", place, level="A2", key=key, lemmas=["Tisch"])]}),
        publish_too=True)
    assert live(raw_db) == [("test-1", "A2")]

    async def cards():
        return await SqlGrammarRepository(store._sessions).cards()

    served = run(cards())

    def practice(can) -> list[str]:
        card = next(c for c in served_for(served, can, 2)["cards"] if c["key"] == key)
        return [p["type"] for p in card["practice"]]

    assert "grammar.place" in practice(ALL)
    assert "grammar.place" not in practice(ALL - {("grammar.place", 1)})
    assert len(practice(ALL)) == len(practice(ALL - {("grammar.place", 1)})) + 1


def test_a_delivery_that_isnt_whole_writes_nothing(store, raw_db, tmp_path):
    folder = delivery(tmp_path / "d", {"test-delivery-a1": [line(1, "gap", gap("Bus"))]})
    (folder / "test-delivery-a1.jsonl").write_text("{}\n")
    code, said = deliver(store, folder)
    assert code == 1 and "isn't the file the manifest names" in said[0]
    (folder / "test-delivery-a1.jsonl").unlink()
    assert "is missing" in deliver(store, folder)[1][0]
    (folder / "manifest.json").unlink()
    assert "no manifest.json" in deliver(store, folder)[1][0]
    assert raw_db.val("select count(*) from public.pieces where batch like 'test-del%'") == 0
