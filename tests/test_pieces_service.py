"""The backend's check of pieces (app/pieces/service.py) and the admin
route, over a store kept in memory. (The same over a real database:
tests/integration/test_pieces_service_sql.py.)"""

import asyncio
from dataclasses import astuple
from uuid import uuid4

import pytest

from app.core.config import get_settings
from app.main import app
from app.pieces.catalog import catalog
from app.pieces.service import CHECKS, Checker, Round, Ticker, check_round, checker_for
from app.pieces.store import get_piece_store
from app.topics.content import topics
from app.pieces.content import step_content
from tests.conftest import bearer, make_token, settings

GAP = {"sentence": "Ich ___ aus Berlin.", "options": ["komme", "kommst", "kommt"],
       "en": "I come from Berlin."}


class MemoryStore:
    """Pieces and topics as rows in dicts, with the store's own calls."""

    def __init__(self) -> None:
        self.pieces: dict[str, dict] = {}
        self.topics: dict[str, dict] = {}
        self.compositions: dict[str, list[dict]] = {}
        self.cards_: dict[str, dict] = {}
        self.card_pieces: dict[str, list[dict]] = {}
        self.busy = False
        self.writes = 0
        self.rounds = 0

    def add(self, piece_id: str, type_: str, data: dict, **more) -> dict:
        row = {"id": piece_id, "type": type_, "v": 1, "data": data, "topic_id": None,
               "level": None, "origin": "manual", "licence": None, "attribution": None,
               "status": "draft", "owner": "manual", "rev": 1, "checksum": "c1",
               "checked_checksum": None, "checked_with": None, "check_report": None} | more
        self.pieces[piece_id] = row
        return row

    async def stamp(self) -> str:
        return f"{self.writes}/{sorted((p['id'], p['checksum']) for p in self.pieces.values())}"

    async def checking(self, work):
        if self.busy:
            return None
        self.busy = True
        try:
            self.rounds += 1
            await asyncio.sleep(0)
            return await work(self)
        finally:
            self.busy = False

    async def unchecked_pieces(self, catalog_hash, limit):
        return [dict(p) for p in self.pieces.values() if p["status"] != "retired" and (
            p["checked_checksum"] != p["checksum"] or p["checked_with"] != catalog_hash)][:limit]

    async def write_piece(self, piece_id, checksum, report, catalog_hash):
        row = self.pieces[piece_id]
        if row["checksum"] != checksum:
            return False
        row.update(checked_checksum=checksum, checked_with=catalog_hash, check_report=report)
        self.writes += 1
        return True

    async def unchecked_topics(self, catalog_hash, limit):
        return [dict(t) for t in self.topics.values() if t["status"] != "retired" and (
            t.get("checked_checksum") != t["checksum"]
            or t.get("checked_with") != catalog_hash)][:limit]

    async def composition(self, topic_ids):
        return {i: self.compositions.get(i, []) for i in topic_ids}

    async def write_topic(self, topic_id, checksum, report, catalog_hash):
        row = self.topics[topic_id]
        if row["checksum"] != checksum:
            return False
        row.update(checked_checksum=checksum, checked_with=catalog_hash, check_report=report)
        self.writes += 1
        return True

    async def piece(self, piece_id):
        return self.pieces.get(piece_id)

    async def topic_items(self, topic_id, but=None):
        return [p for p in self.pieces.values() if p["topic_id"] == topic_id
                and p["type"] in ("words", "dialogue") and p["id"] != but]

    async def nouns(self):
        return {}

    async def live_cards(self):
        """The repo's cards, and those of this store that passed their check."""
        from app.pieces.content import repo_cards

        return {c.pattern_key for c in repo_cards()} | {
            key for key, card in self.cards_.items()
            if card.get("check_report", {}).get("ok")}

    async def unchecked_cards(self, catalog_hash, limit):
        return [dict(c) for c in self.cards_.values() if c["status"] != "retired" and (
            c.get("checked_checksum") != c["checksum"]
            or c.get("checked_with") != catalog_hash)][:limit]

    async def cards(self, piece_ids=None):
        return [dict(c) for c in self.cards_.values() if c["status"] != "retired"]

    async def card_composition(self, keys):
        return {k: self.card_pieces.get(k, []) for k in keys}

    async def write_card(self, pattern_key, checksum, report, catalog_hash):
        row = self.cards_[pattern_key]
        if row["checksum"] != checksum:
            return False
        row.update(checked_checksum=checksum, checked_with=catalog_hash, check_report=report)
        self.writes += 1
        return True

    def add_card(self, card) -> None:
        """A grammar card of the repo's content, as the seed stored it."""
        self.cards_[card.pattern_key] = {"pattern_key": card.pattern_key,
                                         "fields": card.fields, "checksum": "g1",
                                         "status": "published"}
        self.card_pieces[card.pattern_key] = [
            {"id": p.id, "type": p.type, "v": p.v, "data": p.data, "role": p.role,
             "home": None} for p in card.pieces]

    def add_topic(self, topic) -> None:
        """A topic of the repo's content, as the move stored it."""
        from tests.test_pieces_models import as_pieces

        fields, pieces = as_pieces(topic)
        rows = []
        for n, piece in enumerate(pieces):
            bound = catalog().get(piece.type).meta["binding"] == "bound"
            row = self.add(f"{topic.id}.{piece.type}.{n}", piece.type, piece.data,
                           topic_id=topic.id if bound else None, status="published",
                           level=topic.level.value)
            rows.append({"id": row["id"], "type": piece.type, "v": 1, "data": piece.data,
                         "optional": False, "home": row["topic_id"]})
        fields.pop("format")  # the database has no such column
        self.topics[topic.id] = {"id": topic.id, "fields": fields, "checksum": "t1",
                                 "status": "published"}
        self.compositions[topic.id] = rows


def checker() -> Checker:
    return asyncio.run(checker_for(settings(), MemoryStore()))


def test_a_round_checks_what_is_new_and_writes_plain_reports():
    store = MemoryStore()
    store.add("m.gap.good", "gap", GAP)
    store.add("m.gap.bad", "gap", {"sentence": "Ich komme.", "options": ["a", "b", "c"]})
    done = asyncio.run(check_round(store, checker()))
    assert done == Round(pieces=2, pieces_refused=1)
    good, bad = store.pieces["m.gap.good"], store.pieces["m.gap.bad"]
    assert good["check_report"] == {"ok": True, "errors": [], "warnings": [], "checked": True,
                                    "by": "backend", "catalog": catalog().hash,
                                    "checks": CHECKS}
    assert good["checked_checksum"] == "c1"
    assert good["checked_with"] == checker().stamp
    assert bad["check_report"]["errors"] == [{
        "rule": "one_gap", "path": "sentence",
        "message": "The sentence has exactly one gap (___). (it has 0)"}]
    # Nothing left to do: the next round checks nothing.
    assert asyncio.run(check_round(store, checker())) == Round()


def test_a_changed_piece_and_a_changed_catalog_are_checked_again():
    store = MemoryStore()
    store.add("m.gap.1", "gap", GAP)
    asyncio.run(check_round(store, checker()))
    store.pieces["m.gap.1"].update(data=GAP | {"sentence": "Ich komme."}, checksum="c2")
    assert asyncio.run(check_round(store, checker())) == Round(pieces=1, pieces_refused=1)
    store.pieces["m.gap.1"]["checked_with"] = "an older catalog"
    assert asyncio.run(check_round(store, checker())).pieces == 1
    store.pieces["m.gap.1"]["status"] = "retired"
    store.pieces["m.gap.1"]["checksum"] = "c3"
    assert asyncio.run(check_round(store, checker())) == Round()


def test_a_report_isnt_written_for_content_that_changed_meanwhile():
    store = MemoryStore()
    store.add("m.gap.1", "gap", GAP)

    async def edited_while_checking():
        rows = await store.unchecked_pieces("stamp", 10)
        store.pieces["m.gap.1"]["checksum"] = "c2"  # edited in the dashboard
        return await store.write_piece("m.gap.1", rows[0]["checksum"], {"ok": True}, "x")

    assert asyncio.run(edited_while_checking()) is False
    assert store.pieces["m.gap.1"]["check_report"] is None


def test_every_topic_of_today_passes_the_backends_check():
    store = MemoryStore()
    for topic in topics():
        store.add_topic(topic)
    rounds = []  # (one round takes BATCH pieces)
    while (done := asyncio.run(check_round(store, checker()))).any:
        rounds.append(astuple(done))
    assert Round(*map(sum, zip(*rounds, strict=True))) == Round(pieces=501, topics=52)
    # No warning but spelling's: a few rare compounds and surnames the word
    # list doesn't have, nearly all in the B1 to C2 texts.
    warned = {t["id"]: {w["rule"] for w in t["check_report"]["warnings"]}
              for t in store.topics.values() if t["check_report"]["warnings"]}
    assert set().union(*warned.values()) == {"spelling"}
    assert len(warned) < 20


def test_a_topic_whose_composition_broke_is_refused_with_the_rule():
    store = MemoryStore()
    store.add_topic(topics()[0])
    pick = next(p for p in store.pieces.values() if p["type"] == "hear_pick")
    pick["data"] = pick["data"] | {"line": "l3"}
    next(c for c in store.compositions["hallo"] if c["id"] == pick["id"])["data"] = pick["data"]
    done = asyncio.run(check_round(store, checker()))
    assert done.topics_refused == 1 and done.pieces_refused == 0
    assert [e["rule"] for e in store.topics["hallo"]["check_report"]["errors"]] == [
        "hear_pick_names_a_line"]


def test_only_one_instance_checks_at_a_time():
    store = MemoryStore()
    store.add("m.gap.1", "gap", GAP)

    async def two():
        return await asyncio.gather(check_round(store, checker_), check_round(store, checker_))

    checker_ = checker()
    first, second = asyncio.run(two())
    assert first == Round(pieces=1) and second is None and store.rounds == 1


def test_the_ticker_forgets_the_kept_content_only_when_something_changed():
    store, forgotten = MemoryStore(), []
    store.add("m.gap.1", "gap", GAP)

    async def make():
        return checker_

    checker_ = checker()
    ticker = Ticker(store, make, lambda: forgotten.append(1))
    asyncio.run(ticker.tick())  # the first look only notes where things stand
    assert forgotten == []
    asyncio.run(ticker.tick())
    assert forgotten == []
    store.pieces["m.gap.1"]["checksum"] = "c2"  # edited
    asyncio.run(ticker.tick())  # checked in this tick, then forgotten
    assert forgotten == [1] and store.pieces["m.gap.1"]["checked_checksum"] == "c2"
    asyncio.run(ticker.tick())
    assert forgotten == [1]


def test_a_piece_from_outside_needs_an_allowed_licence_and_its_attribution():
    c = checker()
    row = {"type": "gap", "v": 1, "data": GAP, "origin": "scraped"}
    assert [e["rule"] for e in c.piece(row)["errors"]] == ["licence_known", "attribution_given"]
    assert [e["rule"] for e in c.piece(row | {"licence": "CC BY 2.0"})["errors"]] == [
        "licence_known", "attribution_given"]
    ok = row | {"licence": "CC-BY-2.0-FR", "attribution": "Tatoeba (tatoeba.org), CK"}
    assert c.piece(ok)["ok"]
    strict = Checker(c.catalog, c.patterns, c.cards, c.lexicon, allowed_licences=("CC0",))
    assert [e["rule"] for e in strict.piece(ok)["errors"]] == ["licence_allowed"]
    assert strict.piece(ok | {"licence": "CC0-1.0"})["ok"]
    # Our own work needs none.
    assert c.piece(row | {"origin": "authored"})["ok"]
    assert c.piece(row | {"origin": "generated"})["ok"]


def test_the_default_licence_families_are_the_briefs():
    licences = catalog().licences
    assert licences["allowed_by_default"] == ["CC0", "CC-BY", "CC-BY-SA", "public-domain",
                                              "own-work", "permission"]
    assert {"CC-BY-2.0-FR", "CC-BY-SA-4.0", "CC0-1.0", "public-domain", "own-work",
            "permission"} <= set(licences["names"])
    assert settings(allowed_licences="CC0, CC-BY").allowed_licences == ["CC0", "CC-BY"]
    assert settings().pieces_check_seconds == 60 and settings().admin_user_ids == []


# ---- POST /v1/admin/pieces/validate -----------------------------------------------------

ADMIN = uuid4()


@pytest.fixture
def store(client):
    store = MemoryStore()
    app.dependency_overrides[get_piece_store] = lambda: store
    app.dependency_overrides[get_settings] = lambda: settings(
        live_voices="cedar,marin", admin_user_ids=str(ADMIN))
    return store


def post(client, body, who=ADMIN):
    return client.post("/v1/admin/pieces/validate", json=body,
                       headers=bearer(make_token(who)))


def test_only_admins_validate(client, store):
    assert post(client, {"type": "gap", "data": GAP}, who=uuid4()).status_code == 403
    assert client.post("/v1/admin/pieces/validate", json={}).status_code == 401
    assert post(client, {"type": "gap", "data": GAP}).status_code == 200


def test_a_pasted_piece_gets_its_report_and_nothing_is_saved(client, store):
    r = post(client, {"type": "gap", "data": {"sentence": "Ich komme.", "options": ["a"]},
                      "level": "A1"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] is None and body["status"] is None and body["level"] == "A1"
    assert not body["report"]["ok"]
    assert [(e["rule"], e["path"]) for e in body["report"]["errors"]] == [("schema", "options")]
    assert store.writes == 0 and store.pieces == {}
    good = post(client, {"type": "gap", "data": GAP}).json()
    assert good["report"]["ok"] and good["data"] == GAP
    unknown = post(client, {"type": "crossword", "data": {}}).json()
    assert [e["rule"] for e in unknown["report"]["errors"]] == ["a_type_of_the_catalog"]


def test_a_stored_draft_is_checked_by_its_id(client, store):
    store.add("m.gap.draft", "gap", GAP | {"sentence": "Ich ___ ___."}, level="A1")
    body = post(client, {"id": "m.gap.draft"}).json()
    assert (body["id"], body["status"], body["type"]) == ("m.gap.draft", "draft", "gap")
    assert [e["rule"] for e in body["report"]["errors"]] == ["one_gap"]
    assert store.pieces["m.gap.draft"]["check_report"] is None  # nothing written
    assert post(client, {"id": "m.gap.none"}).status_code == 404
    assert post(client, {}).status_code == 422
    assert post(client, {"id": "m.gap.draft", "type": "gap", "data": GAP}).status_code == 422


def test_a_bound_piece_is_held_to_what_it_points_at_in_its_topic(client, store):
    hallo = topics()[0]
    store.add_topic(hallo)
    pick = step_content(next(s for s in hallo.steps if s.kind == "hear_pick"))
    assert post(client, {"type": "hear_pick", "data": pick,
                         "topic_id": "hallo"}).json()["report"]["ok"]
    wrong = post(client, {"type": "hear_pick", "data": pick | {"line": "l9"},
                          "topic_id": "hallo"}).json()
    assert [e["rule"] for e in wrong["report"]["errors"]] == ["hear_pick_names_a_line"]
    # Without its topic only the piece itself is checked.
    assert post(client, {"type": "hear_pick",
                         "data": pick | {"line": "l9"}}).json()["report"]["ok"]


def test_no_learner_route_asks_for_the_piece_store():
    """A learner's request never checks or writes pieces: only the admin
    route depends on the store."""
    def depends_on_store(dependant) -> bool:
        return dependant.call is get_piece_store or any(
            depends_on_store(d) for d in dependant.dependencies)

    def routes(found):
        for route in found:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                yield from routes(inner.routes)
            elif hasattr(route, "dependant"):
                yield route

    every = list(routes(app.routes))
    assert len(every) > 20
    using = {route.path for route in every if depends_on_store(route.dependant)}
    assert using == {"/admin/pieces/validate"}


def test_every_grammar_card_of_today_passes_the_backends_check():
    from app.pieces.content import repo_cards

    store = MemoryStore()
    for card in repo_cards():
        store.add_card(card)
    done = asyncio.run(check_round(store, checker()))
    assert (done.cards, done.cards_refused) == (42, 0)
    # (A prompt that quotes an English word is all the spelling warning finds.)
    warned = {key: {w["rule"] for w in c["check_report"]["warnings"]}
              for key, c in store.cards_.items() if c["check_report"]["warnings"]}
    assert warned == {"word_choice.false_friend": {"spelling"}}
    # A card with one example: refused, with the rule.
    one = repo_cards()[0]
    scene, _, *rest = store.card_pieces[one.pattern_key]
    store.card_pieces[one.pattern_key] = [scene, *rest]
    store.cards_[one.pattern_key]["checksum"] = "g2"
    done = asyncio.run(check_round(store, checker()))
    assert (done.cards, done.cards_refused) == (1, 1)
    assert [e["rule"] for e in store.cards_[one.pattern_key]["check_report"]["errors"]] == [
        "two_examples"]


def test_a_topic_refused_for_a_card_that_wasnt_live_is_checked_again():
    """Nothing else would bring it back: its own content didn't change."""
    from app.pieces.store import unchecked_topics_statement

    assert "grammar_needs_a_live_card" in str(unchecked_topics_statement())
