""""Diskutier es live mit {tutor}": the app opens the usual call with the
topic the learner comes from (`/v1/live?topic=…`), and the tutor's
instructions get one line about it. Nothing else in the call changes."""

from uuid import uuid4

from app.learners.schemas import CefrLevel, Learner
from app.topics.content import topics as authored
from app.tutor.persona import instructions_for
from tests.conftest import MemoryRecorder, bearer, make_token
from tests.prepared_topic import PREPARED


def lines(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip()]


def learner() -> Learner:
    return Learner(id=uuid4(), display_name="Mia", level=CefrLevel.B1)


def test_a_prepared_topic_is_one_line_more_in_the_instructions():
    mia = learner()
    plain = instructions_for(mia)
    with_topic = instructions_for(mia, topic=PREPARED)
    added = [line for line in lines(with_topic) if line not in lines(plain)]
    assert len(lines(with_topic)) == len(lines(plain)) + 1
    assert len(added) == 1
    (line,) = added
    assert '"Homeoffice oder Büro?"' in line
    assert "both sides" in line and "take no side yourself" in line
    # Everything else exactly as without it.
    assert with_topic.replace(line + "\n", "").replace("\n\n\n", "\n\n") == plain


def test_a_practised_training_asks_for_a_role_play():
    baecker = next(t for t in authored() if t.id == "baecker")
    line, = [x for x in lines(instructions_for(learner(), topic=baecker))
             if x not in lines(instructions_for(learner()))]
    assert '"Beim Bäcker"' in line and "role play" in line


def _started(client, query: str) -> dict:
    token = make_token(sub=uuid4())
    MemoryRecorder.instances.clear()
    with client.websocket_connect(f"/v1/live{query}", headers=bearer(token)) as ws:
        ws.receive_json()  # no upstream in tests: an error, then closed
    return MemoryRecorder.instances[0].start_event["session"]


def test_the_call_carries_the_topic_into_the_instructions(client, topics):
    topics.authored.append(PREPARED)
    plain = _started(client, "")
    with_topic = _started(client, "?topic=probe_debate")
    assert len(lines(with_topic["instructions"])) == len(lines(plain["instructions"])) + 1
    assert '"Homeoffice oder Büro?"' in with_topic["instructions"]
    # Nothing else in the call changes: voice, model, greeting, the rest.
    assert {k: v for k, v in with_topic.items() if k != "instructions"} == {
        k: v for k, v in plain.items() if k != "instructions"}


def test_a_topic_the_server_doesnt_have_adds_nothing(client):
    plain = _started(client, "")["instructions"]
    for query in ("?topic=nicht_da", "?topic=..%2Fsecrets", "?topic=", "?topic=A1"):
        assert _started(client, query)["instructions"] == plain, query


def test_a_content_read_that_fails_never_stops_the_call(client, topics):
    topics.fail = RuntimeError("database away")  # the content can't be read
    start = _started(client, "?topic=baecker")
    assert start["instructions"].startswith("You are Nico,")
    assert '"Beim Bäcker"' not in start["instructions"]
