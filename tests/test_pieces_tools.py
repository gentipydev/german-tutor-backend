"""The content tools without a database: the seed (what changed, as SQL),
the snapshot's files, the import's reading and the app's fixture
(app/pieces/seed.py, snapshot.py, importer.py, tools.py). With a database:
tests/integration/test_pieces_tools.py."""

import copy
import json
import shutil
from pathlib import Path

import pytest

from app.pieces import importer, seed, snapshot, tools
from app.pieces.catalog import catalog
from app.pieces.content import ROOT, load
from tests.test_pieces_service import checker

SAMPLE = Path(__file__).resolve().parents[1] / "catalog" / "import" / "sample.jsonl"
FROZEN = Path(__file__).parent / "snapshots" / "frozen_2026_12_18"
GAP = {"sentence": "Ich ___ aus Berlin.", "options": ["komme", "kommst", "kommt"],
       "en": "I come from Berlin."}


@pytest.fixture
def content(tmp_path) -> Path:
    """A copy of content/ (with its snapshot) to change."""
    shutil.copytree(ROOT, tmp_path / "content")
    return tmp_path / "content"


def edit(content: Path, topic: str, change) -> None:
    path = content / "topics" / f"{topic}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    change(raw)
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def found_in(content: Path) -> seed.Changes:
    return seed.changes(load(content), snapshot.read(content / "snapshot"))


def piece(raw: dict, piece_id: str) -> dict:
    return next(p for p in raw["pieces"] if p["id"] == piece_id)


def test_the_repos_content_and_its_snapshot_say_the_same():
    """Nothing is owed: the snapshot (exported from the moved database) is
    content/."""
    found = seed.changes(load(), snapshot.read(tools.SNAPSHOT))
    assert not found.any and not found.conflicts
    code, said = tools.seed_migration(checker(), "nothing", check_only=True)
    assert code == 0 and said[-1].endswith("nothing to seed")


def test_only_what_changed_is_written(content):
    edit(content, "hallo", lambda t: piece(t, "hallo.gap.1")["data"].update(en="I'm Tom."))
    found = found_in(content)
    assert [p["id"] for p in found.pieces] == ["hallo.gap.1"]
    assert not found.topics and not found.composed and not found.retired
    text = seed.sql(found, "stamp-1")
    assert text.count("insert into public.pieces") == 1 and "public.topics" not in (
        text.split("-- Rows edited by hand")[0])
    assert "I''m Tom." in text
    assert "where public.pieces.owner = 'repo' and not public.pieces.hand_edited;" in text
    assert text.index("set_config('app.pieces_seed', 'on', false)") < text.index("insert into")
    assert text.rstrip().endswith(seed.END)
    assert "set_config('app.pieces_seed', '', false)" in text
    assert "set_config('app.pieces_catalog', 'stamp-1', false)" in text
    assert "raise warning 'seed conflict: the piece %" in text


def test_a_topics_fields_its_order_a_new_and_a_removed_piece(content):
    def change(t):
        t["title_en"] = "Hi!"
        gap = piece(t, "hallo.gap.1")
        t["pieces"].remove(gap)
        t["pieces"].insert(4, {"id": "hallo.gap.2", "type": "gap", "v": 1, "data": GAP})

    edit(content, "hallo", change)
    found = found_in(content)
    assert [p["id"] for p in found.pieces] == ["hallo.gap.2"]
    assert found.pieces[0]["level"] == "A0" and found.pieces[0]["topic_id"] is None
    assert [t["id"] for t in found.topics] == ["hallo"] and found.topics[0]["position"] == 0
    assert [i for i, _ in found.composed] == ["hallo"]
    assert found.retired == ["hallo.gap.1"]
    text = seed.sql(found)
    assert "set position = position + 10000" in text
    assert "delete from public.topic_pieces c using public.topics t" in text
    assert "update public.pieces set status = 'retired'" in text and "delete from public.pieces" not in text
    assert "('hallo', 4, 'hallo.gap.2', false)" in text


def test_the_order_of_the_topics_is_their_position(content):
    path = content / "topics" / "_order.json"
    order = json.loads(path.read_text())
    order[0], order[1] = order[1], order[0]
    path.write_text(json.dumps(order))
    found = found_in(content)
    assert {(t["id"], t["position"]) for t in found.topics} == {("cafe", 0), ("hallo", 1)}
    assert not found.pieces and not found.composed


def test_a_row_edited_by_hand_is_a_conflict_and_is_left_alone(content):
    path = content / "snapshot" / "topics" / "hallo.json"
    known = json.loads(path.read_text(encoding="utf-8"))
    piece(known, "hallo.gap.1")["row"]["hand_edited"] = True
    piece(known, "hallo.gap.1")["data"]["en"] = "Edited in the dashboard."
    path.write_text(json.dumps(known, ensure_ascii=False))
    edit(content, "hallo", lambda t: piece(t, "hallo.gap.1")["data"].update(en="I'm Tom."))
    edit(content, "hallo", lambda t: piece(t, "hallo.article.1")["data"].update(en="a name"))
    found = found_in(content)
    assert found.conflicts == ["piece hallo.gap.1"]
    assert [p["id"] for p in found.pieces] == ["hallo.article.1"]
    code, said = tools.seed_migration(checker(), "names", content=content,
                                      snapshot_root=content / "snapshot",
                                      migrations=content, stamp="20270101000000")
    assert code == 0 and any("conflict: the piece hallo.gap.1" in line for line in said)
    written = (content / "20270101000000_content_names.sql").read_text(encoding="utf-8")
    assert "hallo.article.1" in written and "'hallo.gap.1', 'gap'" not in written
    assert "Way back" in written and "undo_names" in written
    # The snapshot notes what was written and keeps the hand's version of the other.
    after = snapshot.read(content / "snapshot").pieces()
    assert after["hallo.article.1"]["data"]["en"] == "a name"
    assert after["hallo.gap.1"]["data"]["en"] == "Edited in the dashboard."
    assert after["hallo.gap.1"]["row"]["hand_edited"] is True
    # The next seed has nothing to write, and still names the conflict.
    again = found_in(content)
    assert not again.any and again.conflicts == ["piece hallo.gap.1"]


def test_a_seed_is_refused_when_the_content_has_an_error(content):
    edit(content, "hallo", lambda t: piece(t, "hallo.gap.1")["data"].update(
        sentence="Ich heiße Tom."))
    code, said = tools.seed_migration(checker(), "broken", content=content,
                                      snapshot_root=content / "snapshot", migrations=content)
    assert code == 1 and "nothing written" in said[0]
    assert any("exactly one gap" in line for line in said)
    assert not list(content.glob("*.sql"))
    # A composition error too: a listening exercise whose line is gone.
    edit(content, "hallo", lambda t: (
        piece(t, "hallo.gap.1")["data"].update(sentence="Ich ___ Tom."),
        piece(t, "hallo.hear_pick.1")["data"].update(line="l9")))
    code, said = tools.seed_migration(checker(), "broken", content=content,
                                      snapshot_root=content / "snapshot", migrations=content)
    assert code == 1 and any("hear_pick names a line" in line for line in said)


def test_a_piece_someone_else_owns_stops_the_seed(content):
    path = content / "snapshot" / "topics" / "hallo.json"
    known = json.loads(path.read_text(encoding="utf-8"))
    piece(known, "hallo.gap.1")["row"]["owner"] = "manual"
    path.write_text(json.dumps(known, ensure_ascii=False))
    edit(content, "hallo", lambda t: piece(t, "hallo.gap.1")["data"].update(en="x"))
    with pytest.raises(ValueError, match="isn't the repo's"):
        found_in(content)


def test_the_snapshot_reads_back_what_it_wrote(tmp_path):
    known = snapshot.read(tools.SNAPSHOT)
    assert len(known.topics) == 56 and len(known.cards) == 42 and not known.loose
    assert len(known.pieces()) == 561 + 294
    extra = copy.deepcopy(known)
    extra.loose["m.gap.x"] = snapshot.piece_entry({
        "id": "m.gap.x", "type": "gap", "v": 1, "data": GAP, "status": "draft",
        "owner": "manual", "origin": "manual", "batch": None, "lemmas": [], "tags": []})
    extra.loose["i.b1.gap.y"] = snapshot.piece_entry({
        "id": "i.b1.gap.y", "type": "gap", "v": 1, "data": GAP, "status": "draft",
        "owner": "import", "origin": "scraped", "batch": "b1", "licence": "CC0-1.0"})
    assert snapshot.write(tmp_path, extra) == 56 + 42 + 2
    assert sorted(p.name for p in (tmp_path / "pieces").iterdir()) == ["b1.json", "manual.json"]
    back = snapshot.read(tmp_path)
    assert back.topics == known.topics and set(back.loose) == {"m.gap.x", "i.b1.gap.y"}
    assert back.cards == known.cards
    card = json.loads((tmp_path / "grammar" / "word_order.verb_second.json").read_text(
        encoding="utf-8"))
    assert card["row"] == {"position": 5, "status": "published", "owner": "repo"}
    assert [(p["id"], p["role"]) for p in card["pieces"]][:4] == [
        ("grammar.word_order.verb_second.grammar.scene.1", "scene"),
        ("grammar.word_order.verb_second.grammar.example.1", "example"),
        ("grammar.word_order.verb_second.grammar.example.2", "example"),
        ("grammar.word_order.verb_second.choice.1", "exercise")]
    assert card["pieces"][0]["row"] == {"status": "published", "owner": "repo",
                                        "origin": "authored", "level": "A1",
                                        "pattern_key": "word_order.verb_second"}
    assert back.loose["m.gap.x"]["row"] == {"status": "draft", "owner": "manual",
                                            "origin": "manual"}
    hallo = json.loads((tmp_path / "topics" / "hallo.json").read_text(encoding="utf-8"))
    assert hallo["row"] == {"position": 0, "status": "published", "owner": "repo"}
    assert hallo["pieces"][1] == {"id": "hallo.listen.1", "type": "listen", "v": 1,
                                  "optional": True,
                                  "row": {"status": "published", "owner": "repo",
                                          "origin": "authored", "topic_id": "hallo",
                                          "level": "A0"}, "data": {}}


def test_the_apps_fixture_is_the_frozen_course_set():
    body = json.loads(tools.app_topics())
    frozen = json.loads((FROZEN / "content_topics_v3.json").read_text(encoding="utf-8"))
    assert body == frozen


# ---- The import -------------------------------------------------------------------------

def line(**changes) -> str:
    row = {"type": "gap", "v": 1, "data": GAP, "level": "A1", "external_id": "t-1",
           "licence": "CC-BY-2.0-FR",
           "source": [{"url": "https://tatoeba.org/en/sentences/show/1", "title": "Tatoeba 1",
                       "licence": "CC-BY-2.0-FR", "attribution": "CK on Tatoeba"},
                      {"url": "https://tatoeba.org/en/sentences/show/2", "title": "Tatoeba 2",
                       "licence": "CC-BY-2.0-FR", "attribution": "MUIRIEL on Tatoeba"}]}
    row.update(changes)
    return json.dumps({k: v for k, v in row.items() if v is not None}, ensure_ascii=False)


def test_a_line_becomes_a_draft_with_where_it_came_from():
    found = importer.read([line()], "b1", catalog())
    assert len(found.rows) == 1
    row = found.rows[0]
    assert (row["owner"], row["status"], row["batch"], row["origin"]) == (
        "import", "draft", "b1", "scraped")
    assert row["licence"] == "CC-BY-2.0-FR"
    assert row["attribution"] == "CK on Tatoeba; MUIRIEL on Tatoeba"
    assert row["source_url"].endswith("/1") and len(row["sources"]) == 2
    assert row["external_id"] == "t-1" and row["level"] == "A1"


def test_lines_that_are_refused_say_why():
    lines = [
        "not json",
        line(v=0),
        line(data=GAP | {"sentence": "Ich komme."}, external_id="t-2"),
        line(licence=None, source=None, origin="scraped", external_id="t-3"),
        line(licence="CC-BY-NC-4.0", external_id="t-4"),
        line(surprise=1, external_id="t-5"),
        line(level="A9", external_id="t-6"),
        "",
        line(type="grammar.card", external_id="t-7"),
    ]
    found = importer.read(lines, "b1", catalog())
    assert found.rows == []
    said = {l.number: " ".join(l.errors) for l in found.lines}
    assert "not JSON" in said[1]
    assert "gap@0 is not in the catalog" in said[2]
    assert "exactly one gap" in said[3]
    assert "names its licence" in said[4] and "attribution" in said[4]
    assert "names its licence" in said[5]  # a name the catalog doesn't have
    assert "unknown fields: surprise" in said[6]
    assert "level 'A9'" in said[7]
    assert "grammar.card@1 is not in the catalog" in said[9]
    assert "8 lines: 0 taken as drafts, 0 duplicates, 8 refused" in found.report()


def test_duplicates_by_external_id_and_by_content_in_the_file_and_the_database():
    spaced = GAP | {"sentence": "Ich  ___ aus Berlin. "}
    other = GAP | {"sentence": "Du ___ aus Bonn.", "options": ["kommst", "komme", "kommt"]}
    existing = [{"id": "repo.gap.9", "type": "gap", "data": other, "external_id": None},
                {"id": "i.old.gap.1", "type": "gap", "data": {"x": 1}, "external_id": "t-old"}]
    found = importer.read([
        line(),
        line(external_id="t-1", data=other | {"en": "x"}),  # the same external id
        line(external_id="t-2", data=spaced),  # the same content but for spaces
        line(external_id="t-3", data=other),  # in the database already
        line(external_id="t-old", data=GAP | {"en": "Different."}),  # its id is known
        line(external_id="t-4", type="build", data={
            "sentence": "___ ___ aus Berlin.", "tiles": ["Ich", "komme"]}),
    ], "b1", catalog(), existing)
    assert [l.duplicate_of for l in found.lines] == [
        None, "line 1", "line 1", "repo.gap.9", "i.old.gap.1", None]
    assert len(found.rows) == 2 and "3 duplicates" not in found.report()
    assert "4 duplicates" in found.report()


def test_our_own_and_generated_pieces_need_no_licence_and_higher_levels_warn():
    found = importer.read([
        line(source=None, licence=None, external_id="g-1"),
        line(source=None, licence="own-work", origin="authored", external_id="g-2",
             data=GAP | {"en": "Other."}, level="B2"),
        line(source=None, licence="own-work", origin="authored", external_id="g-3",
             data=GAP | {"en": "A third."}, level="B1"),
    ], "b1", catalog())
    assert [r["origin"] for r in found.rows] == ["generated", "authored", "authored"]
    assert "the catalog's depth is A0 to B1" in " ".join(found.lines[1].warnings)
    assert not found.lines[0].warnings and not found.lines[2].warnings


def test_the_sample_file_is_taken_but_for_its_two_duplicates():
    known = snapshot.read(tools.SNAPSHOT).pieces()
    existing = [{"id": i, "type": p["type"], "data": p["data"], "external_id": None}
                for i, p in known.items()]
    found = importer.read(SAMPLE.read_text(encoding="utf-8").splitlines(), "sample",
                          catalog(), existing, checker().context())
    assert len(found.lines) == 23 and len(found.rows) == 21
    assert [l.duplicate_of for l in found.lines if l.duplicate_of] == [
        "line 1", "hallo.article.1"]
    assert not any(l.errors for l in found.lines)
    assert {r["level"] for r in found.rows} == {"A0", "A1", "A2"}
    assert {r["type"] for r in found.rows} == {"gap", "build", "article", "match", "words"}
    assert all(r["licence"] in catalog().licences["names"] and r["attribution"]
               for r in found.rows)
    # The dictionary knows their nouns: no article warning, no spelling warning.
    rules = " ".join(w for l in found.lines for w in l.warnings)
    assert "hasn't met" not in rules and "word list" not in rules


def test_the_template_command_prints_a_valid_piece():
    said = tools.template(catalog(), "gap")
    assert catalog().check_piece("gap", 1, json.loads(said[0])).ok
    assert "no type crossword" in tools.template(catalog(), "crossword")[0]
    assert "has the versions [1]" in tools.template(catalog(), "gap", 3)[0]


# ---- What the app gets from the repo ----------------------------------------------------

def test_the_apps_copy_is_the_catalog_without_the_lexicon_the_sample_and_the_guides():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import pieces_catalog

    files = pieces_catalog.copied()
    tops = {rel.split("/", 1)[0] for rel in files}
    assert tops == {"types", "topic", "grammar_card", "catalog.json", "common.json",
                    "README.md"}
    assert not any("lexicon" in rel or "import" in rel for rel in files)
    assert "AUTHORING.md" not in files and "IMPORT.md" not in files
    assert files["catalog.json"] == (catalog().root / "catalog.json").read_bytes()
    assert sum(rel.endswith("schema.json") for rel in files) == len(catalog().versions)


def test_the_apps_second_fixture_names_each_steps_piece():
    from tests.test_pieces_serving import stripped

    body = json.loads(tools.app_pieces(catalog()))
    frozen = json.loads((FROZEN / "content_topics_v3.json").read_text(encoding="utf-8"))
    assert stripped(body) == frozen["topics"]
    steps = [s for t in body["topics"] for s in t["steps"]]
    assert len(steps) == 561 and len({s["id"] for s in steps}) == 561
    assert all(s["v"] == 1 and s["rev"] == 1 and s["type"] == s["kind"] for s in steps)
    assert all(t["rev"] == 1 for t in body["topics"])
