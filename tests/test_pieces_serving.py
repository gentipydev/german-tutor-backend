"""What each app can draw (`X-Pieces`): the content sets, the manifest and
the bootstrap for an app that says so, and for one that doesn't
(app/content/topics.py; the bytes of the latter are frozen in
tests/test_frozen_answers.py)."""

import json
from pathlib import Path

from app.api.routes.bootstrap import CATALOG_BEFORE_B1
from app.content.topics import (
    CLASSIC_KINDS,
    capability,
    name_of,
    served_for,
)
from app.pieces.catalog import catalog
from app.pieces.convert import CONVERTERS
from app.pieces.live import PieceRef, plain
from app.topics.content import topics
from tests.conftest import bearer, make_token

FROZEN = Path(__file__).parent / "snapshots" / "frozen_2026_12_18"
ALL = ",".join(t.name for t in catalog().types())
CLASSIC = ",".join(f"{kind}@1" for kind in sorted(CLASSIC_KINDS))
EXTRA = {"id", "type", "v", "rev"}


def frozen(name: str) -> dict:
    return json.loads((FROZEN / f"{name}.json").read_text(encoding="utf-8"))


def stripped(body: dict) -> list:
    """The topics without what `X-Pieces` adds: as an app from before gets them."""
    out = []
    for topic in body["topics"]:
        topic = {k: v for k, v in topic.items() if k != "rev"}
        topic["steps"] = [{k: v for k, v in s.items() if k not in EXTRA}
                          for s in topic["steps"]]
        out.append(topic)
    return out


TOKEN = make_token()  # one learner for all of a test's requests


def get(client, path, pieces=None):
    headers = bearer(TOKEN) | ({"X-Pieces": pieces} if pieces is not None else {})
    return client.get(path, headers=headers)


def test_the_header_is_read_leniently_and_spelled_one_way():
    assert capability(None) is None
    assert capability("") == frozenset()
    can = capability(" gap@1, words@1,grammar.example@2 ,nonsense, gap@0, GAP@1, gap@1")
    assert can == {("gap", 1), ("words", 1), ("grammar.example", 2)}
    assert name_of(can) == "gap@1,grammar.example@2,words@1"


def test_an_app_that_draws_everything_gets_everything_with_each_steps_piece(client):
    r = get(client, "/v1/content/topics?v=3", ALL)
    assert r.status_code == 200, r.text
    body = r.json()
    assert stripped(body) == frozen("content_topics_v3")["topics"]
    assert r.headers["etag"] == f'"{body["version"]}"' and "X-Pieces" in r.headers["vary"]
    assert body["version"] != frozen("content_topics_v3")["version"]
    hallo = body["topics"][0]
    assert hallo["rev"] == 1
    assert [(s["id"], s["type"], s["v"], s["rev"]) for s in hallo["steps"]][:4] == [
        ("hallo.words.1", "words", 1, 1), ("hallo.listen.1", "listen", 1, 1),
        ("hallo.dialogue.1", "dialogue", 1, 1), ("hallo.hear_word.1", "hear_word", 1, 1)]
    assert all(s["kind"] == s["type"] for t in body["topics"] for s in t["steps"])
    # 304 for the same app, not across apps.
    assert client.get("/v1/content/topics?v=3", headers=bearer() | {
        "X-Pieces": ALL, "If-None-Match": r.headers["etag"]}).status_code == 304
    other = get(client, "/v1/content/topics?v=3", CLASSIC)
    assert other.headers["etag"] != r.headers["etag"]


def test_the_older_sets_for_an_app_that_says_what_it_draws(client):
    for v, name in ((1, "content_topics"), (2, "content_topics_v2")):
        body = get(client, f"/v1/content/topics?v={v}", ALL).json()
        assert stripped(body) == frozen(name)["topics"]


def test_an_app_that_cant_draw_an_optional_piece_gets_the_topic_without_it(client):
    """The course's pieces are optional in their topics: an app that draws
    the classic types alone gets exactly what the set `topics.v2` holds,
    counts included (and `course`, which `?v=3` carries)."""
    body = get(client, "/v1/content/topics?v=3", CLASSIC).json()
    classic = frozen("content_topics_v2")["topics"]
    assert [{k: v for k, v in t.items() if k != "course"} for t in stripped(body)] == classic
    assert len(body["topics"]) == 56


def test_an_app_that_cant_draw_a_needed_piece_doesnt_get_the_topic(client):
    without_gap = ",".join(p for p in ALL.split(",") if p != "gap@1")
    body = get(client, "/v1/content/topics?v=3", without_gap).json()
    left = {t["id"] for t in body["topics"]}
    with_gap = {t.id for t in topics() if any(s.kind == "gap" for s in t.steps)}
    assert left == {t.id for t in topics()} - with_gap and with_gap
    assert get(client, "/v1/content/topics?v=3", "").json()["topics"] == []
    # A version it doesn't know is no help: gap@2 isn't gap@1.
    assert get(client, "/v1/content/topics?v=3", without_gap + ",gap@2").json() == body


def test_a_piece_of_another_version_is_converted_when_there_is_a_converter():
    live = [plain(t) for t in topics()][:1]
    gap = next(n for n, s in enumerate(live[0].topic.steps) if s.kind == "gap")
    can = capability(ALL.replace("gap@1", "gap@7"))
    assert served_for(live, can)["topics"] == []
    CONVERTERS["gap", 1, 7] = lambda data: data | {"sentence": data["sentence"].upper()}
    try:
        step = served_for(live, can)["topics"][0]["steps"][gap]
        assert (step["v"], step["type"], step["sentence"]) == (7, "gap", "ICH ___ TOM.")
    finally:
        del CONVERTERS["gap", 1, 7]


def test_an_optional_piece_of_an_unknown_version_is_left_out_alone():
    live = plain(topics()[0])
    refs = tuple(PieceRef(r.id, r.type, 2 if r.type == "hear_word" else r.v, r.rev, r.optional)
                 for r in live.refs)
    body = served_for([type(live)(live.topic, 3, refs)], capability(ALL))
    assert [s["type"] for s in body["topics"][0]["steps"]] == [
        r.type for r in live.refs if r.type != "hear_word"]
    assert body["topics"][0]["rev"] == 3
    assert body["topics"][0]["step_count"] == len(live.refs) - 1


def test_the_manifest_and_the_bootstrap_follow_the_app(client):
    plain_manifest = get(client, "/v1/content/manifest").json()["sets"]
    assert plain_manifest == frozen("content_manifest")["sets"]
    mine = get(client, "/v1/content/manifest", ALL).json()["sets"]
    assert mine["topics.v3"] == get(client, "/v1/content/topics?v=3", ALL).json()["version"]
    assert mine["topics"] == get(client, "/v1/content/topics", ALL).json()["version"]
    assert mine["grammar"] == get(client, "/v1/content/grammar", ALL).json()["version"]
    assert mine["grammar"] != plain_manifest["grammar"]
    assert mine["topics.v3"] != plain_manifest["topics.v3"]

    before = get(client, "/v1/bootstrap").json()
    assert set(before) == {"me", "tutor", "content", "course", "allowance"}
    assert before["content"] == plain_manifest
    after = get(client, "/v1/bootstrap", ALL).json()
    # (This app doesn't say that it knows B1's course: for it nothing of the catalog is new.)
    assert after["catalog"] == {"hash": CATALOG_BEFORE_B1, "format": 1}
    assert after["content"] == mine
    assert {k: v for k, v in after.items() if k not in ("catalog", "content")} == {
        k: v for k, v in before.items() if k != "content"}


def test_the_sets_are_kept_per_capability_a_few_at_a_time(client, content_cache, topics):
    for n in range(40):
        get(client, "/v1/content/topics?v=3", f"gap@1,words@{n + 1}")
    assert topics.content_reads == 1
    import asyncio
    snapshot = asyncio.run(content_cache.topics(topics.content))
    assert len(snapshot._for_apps) == snapshot.KEPT


def test_a_piece_under_cc_by_carries_its_source_for_the_app_to_show():
    from app.pieces.live import build

    hallo = topics()[0]
    pieces = [dict(id=f"hallo.{s.kind}.{n}", type=s.kind, v=1, rev=1, optional=False,
                   data=s.model_dump(mode="json", exclude={"kind"}, exclude_defaults=True))
              for n, s in enumerate(hallo.steps)]
    gap = next(p for p in pieces if p["type"] == "gap")
    gap |= {"licence": "CC-BY-2.0-FR", "attribution": "CK on Tatoeba (https://tatoeba.org)"}
    article = next(p for p in pieces if p["type"] == "article")
    article |= {"licence": "own-work", "attribution": "Sprechi"}  # nothing to show
    pieces = [gap if p["id"] == gap["id"] else article if p["id"] == article["id"] else p
              for p in pieces]
    row = dict(id="hallo", level="A0", title_de=hallo.title_de, title_en=hallo.title_en,
               blurb_de=hallo.blurb_de, blurb_en=hallo.blurb_en, drawing=hallo.drawing,
               minutes=hallo.minutes, course=hallo.course.model_dump(mode="json"), rev=4)
    steps = served_for([build(row, pieces)], capability(ALL))["topics"][0]["steps"]
    sourced = [s for s in steps if "source" in s]
    assert [(s["type"], s["source"]) for s in sourced] == [("gap", {
        "attribution": "CK on Tatoeba (https://tatoeba.org)", "licence": "CC-BY-2.0-FR"})]
